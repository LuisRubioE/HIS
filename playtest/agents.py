"""Agent loop over the Anthropic Messages API with tool use, plus a token budget."""
from __future__ import annotations

import json
import threading
import time
from typing import Any, Callable

from .transcript import Transcript


class BudgetExceeded(RuntimeError):
    pass


# $ per million tokens: (input, output, cache read). Cache writes cost 1.25x input for the
# 5-minute TTL and 2x for the 1-hour TTL. Unknown models are priced like Opus, to err high.
PRICES = {
    "claude-opus-5-5": (4.0, 20.0, 0.20),
    "claude-sonnet-5-5": (2.0, 10.0, 0.20),
    "claude-haiku-5-5": (0.10, 0.50, 0.01),
}
_DEFAULT_PRICE = PRICES["claude-opus-5-5"]


class Budget:
    def __init__(self, max_total_tokens: int):
        self.max_total = max_total_tokens
        self.by_seat: dict[str, dict[str, float]] = {}
        self._lock = threading.Lock()
        self.reserve_for_reports = False   # once true, stop checking (reports must still run)

    def add(self, seat: str, usage: Any, model: str = "") -> dict:
        """Record one call; returns its own numbers (for the per-call transcript line)."""
        inp = getattr(usage, "input_tokens", 0) or 0
        out = getattr(usage, "output_tokens", 0) or 0
        read = getattr(usage, "cache_read_input_tokens", 0) or 0
        write = getattr(usage, "cache_creation_input_tokens", 0) or 0
        cc = getattr(usage, "cache_creation", None)
        write_1h = (getattr(cc, "ephemeral_1h_input_tokens", 0) or 0) if cc is not None else 0
        pin, pout, pread = PRICES.get(model, _DEFAULT_PRICE)
        usd = (inp * pin + out * pout + read * pread
               + (write - write_1h) * pin * 1.25 + write_1h * pin * 2.0) / 1e6
        with self._lock:
            s = self.by_seat.setdefault(seat, {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0,
                                               "calls": 0, "usd": 0.0})
            s["input"] += inp
            s["output"] += out
            s["cache_read"] += read
            s["cache_write"] += write
            s["calls"] += 1
            s["usd"] += usd
        return {"input": inp, "output": out, "cache_read": read, "cache_write": write, "usd": round(usd, 4)}

    def total(self) -> int:
        return int(sum(v["input"] + v["output"] + v["cache_read"] + v["cache_write"] for v in self.by_seat.values()))

    def weighted(self) -> int:
        """Billing-like weight: cache reads cost about a tenth of fresh input."""
        return int(sum(v["input"] + v["output"] * 5 + v["cache_write"] * 1.25 + v["cache_read"] * 0.1
                       for v in self.by_seat.values()))

    def usd(self) -> float:
        return sum(v["usd"] for v in self.by_seat.values())

    def check(self) -> None:
        if self.reserve_for_reports:
            return
        if self.weighted() > self.max_total:
            raise BudgetExceeded(f"token budget exhausted ({self.weighted():,} weighted > {self.max_total:,})")

    def summary(self) -> str:
        lines = ["| Asiento | Llamadas | Entrada | Caché leída | Caché escrita | Salida | USD aprox. |",
                 "|---|---|---|---|---|---|---|"]
        for seat, v in sorted(self.by_seat.items()):
            lines.append(f"| {seat} | {v['calls']} | {v['input']:,} | {v['cache_read']:,} | {v['cache_write']:,} "
                         f"| {v['output']:,} | {v['usd']:.2f} |")
        lines.append(f"\nTotal de tokens: {self.total():,} (ponderado como factura: {self.weighted():,}; "
                     "salida ×5, caché escrita ×1,25, caché leída ×0,1). "
                     f"Coste estimado con las tarifas de cada modelo: ~{self.usd():.2f} USD.")
        return "\n".join(lines)


def _block_to_dict(b: Any) -> dict:
    t = getattr(b, "type", None)
    if t == "text":
        return {"type": "text", "text": b.text}
    if t == "tool_use":
        return {"type": "tool_use", "id": b.id, "name": b.name, "input": b.input}
    return b.model_dump() if hasattr(b, "model_dump") else dict(b)


class AgentRunner:
    """Runs one agent 'floor': a fresh conversation with a shared (cached) system prompt."""

    def __init__(self, client: Any, model: str, system_blocks: list[dict], tools: list[dict],
                 budget: Budget, tx: Transcript, seat: str, max_steps: int, max_tokens: int = 16000,
                 effort: str | None = None):
        self.client = client
        self.model = model
        self.system = system_blocks
        self.tools = tools
        self.budget = budget
        self.tx = tx
        self.seat = seat
        self.max_steps = max_steps
        self.max_tokens = max_tokens
        self.effort = effort

    def _create(self, messages: list, tools: list | None) -> Any:
        delay = 5
        for attempt in range(8):
            try:
                kwargs = dict(model=self.model, max_tokens=self.max_tokens, system=self.system, messages=messages)
                if tools:
                    kwargs["tools"] = tools
                if self.effort:
                    kwargs["output_config"] = {"effort": self.effort}
                # Thinking is always on with these models and counts against max_tokens; a large budget
                # needs streaming to stay clear of HTTP timeouts.
                if self.max_tokens > 16000 and hasattr(self.client.messages, "stream"):
                    with self.client.messages.stream(**kwargs) as st:
                        return st.get_final_message()
                return self.client.messages.create(**kwargs)
            except Exception as exc:   # rate limits, overload, network
                status = getattr(exc, "status_code", None)
                retryable = status in (408, 409, 429, 500, 502, 503, 504, 529) or exc.__class__.__name__ in (
                    "APIConnectionError", "APITimeoutError", "RateLimitError", "InternalServerError", "OverloadedError")
                if not retryable or attempt == 7:
                    raise
                self.tx.info(f"{self.seat}: API {status or exc.__class__.__name__}, retrying in {delay}s")
                time.sleep(delay)
                delay = min(delay * 2, 120)

    @staticmethod
    def _move_cache_breakpoint(messages: list) -> None:
        """Cache the conversation so far: one breakpoint on the newest user turn, none on older ones
        (the API allows four breakpoints; the system prompt uses one)."""
        for m in messages:
            if isinstance(m["content"], list):
                for b in m["content"]:
                    if isinstance(b, dict):
                        b.pop("cache_control", None)
        last = messages[-1]
        if isinstance(last["content"], str):
            last["content"] = [{"type": "text", "text": last["content"]}]
        if last["content"]:
            last["content"][-1]["cache_control"] = {"type": "ephemeral"}

    def run(self, user_text: str, execute: Callable[[str, dict], str], use_tools: bool = True,
            max_tokens: int | None = None) -> str:
        """Returns the text passed to `done` (or the final text when tools are off)."""
        if max_tokens:
            self.max_tokens = max_tokens
        messages: list = [{"role": "user", "content": user_text}]
        final_text = ""
        cut = 0   # responses in a row cut at max_tokens without a tool call (thinking ate the budget)
        for step in range(self.max_steps):
            self.budget.check()
            self._move_cache_breakpoint(messages)
            resp = self._create(messages, self.tools if use_tools else None)
            u = self.budget.add(self.seat, resp.usage, self.model)
            self.tx.usage(self.seat, step, u)
            content = [_block_to_dict(b) for b in resp.content]
            messages.append({"role": "assistant", "content": content})
            texts = [b["text"] for b in content if b["type"] == "text" and b["text"].strip()]
            if texts:
                final_text = "\n".join(texts)
                self.tx.agent(self.seat, "thinks", final_text)
            uses = [b for b in content if b["type"] == "tool_use"]
            if resp.stop_reason == "refusal":   # a declined request: asking again would only burn tokens
                details = getattr(resp, "stop_details", None)
                why = getattr(details, "category", None) if details is not None else None
                self.tx.info(f"{self.seat}: the model declined this request (refusal{', ' + str(why) if why else ''}); floor ended")
                return final_text or "(the model declined this request)"
            if not uses:
                if resp.stop_reason == "max_tokens":
                    cut += 1
                    out_tok = getattr(resp.usage, "output_tokens", None)
                    self.tx.info(f"{self.seat}: response cut at max_tokens ({out_tok} output tokens) "
                                 f"with {'no text' if not texts else 'text'} and no tool call (step {step + 1})")
                else:
                    cut = 0
                if not use_tools:
                    if final_text or resp.stop_reason != "max_tokens" or cut >= 3:
                        return final_text
                    messages.append({"role": "user", "content": "Your answer was cut off before you wrote it. "
                                     "Stop deliberating and write the answer now, concisely."})
                    continue
                if resp.stop_reason == "max_tokens":
                    messages.append({"role": "user", "content": (
                        "Your answer was cut off. Continue, and call `done` when finished." if cut < 2 else
                        "You were cut off again while still deliberating. Stop planning: make your next tool call "
                        "now, one step at a time, and call `done` when finished.")})
                else:
                    messages.append({"role": "user", "content": "Please continue; you must finish by calling the `done` tool."})
                continue
            cut = 0
            results = []
            finished = None
            for u in uses:
                if u["name"] == "done":
                    finished = str(u["input"].get("summary", ""))
                    results.append({"type": "tool_result", "tool_use_id": u["id"], "content": "ok"})
                    continue
                try:
                    out = execute(u["name"], u["input"] or {})
                except Exception as exc:  # a tool crashing must not kill the run
                    out = f"TOOL ERROR (harness): {exc.__class__.__name__}: {exc}"
                    self.tx.info(f"{self.seat}: tool {u['name']} crashed: {exc}")
                if len(out) > 15000:
                    out = out[:15000] + "\n...[truncated]"
                self.tx.agent(self.seat, f"tool {u['name']}", json.dumps(u["input"], ensure_ascii=False)[:300] + " => " + out[:300])
                results.append({"type": "tool_result", "tool_use_id": u["id"], "content": out})
            messages.append({"role": "user", "content": results})
            if finished is not None:
                self.tx.agent(self.seat, "done", finished)
                return finished
        self.tx.info(f"{self.seat}: hit the step limit ({self.max_steps}) without calling done")
        return final_text or "(no summary: step limit reached)"
