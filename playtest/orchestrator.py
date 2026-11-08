"""Runs one playtest: accounts, game, Turn 1 and the following turns, reports."""
from __future__ import annotations

import json
import os
import time
import traceback
from typing import Any

from .agents import AgentRunner, Budget, BudgetExceeded
from .board import MINOR_INIT, Board
from .castle import Castle, CastleError, short_json
from .config import MAJORS, POWER_NAMES, Config
from .prompts import COMMON, MODERATOR_ROLE, REPORT_MODERATOR, REPORT_PLAYER, player_role
from .rules import load_his_rules, load_pip_aid, trim_his_rules
from .tools import NEGOTIATION_TOOL, TOOL_SCHEMAS, WAR_COSTS, Seat
from .transcript import Transcript


class FloorLimit(RuntimeError):
    pass


class AlreadyRan(RuntimeError):
    pass


class Playtest:
    def __init__(self, cfg: Config, llm_client: Any):
        self.cfg = cfg
        self.client = llm_client
        self.tx = Transcript(cfg.output_dir)
        self.budget = Budget(cfg.max_total_tokens)
        self.board = Board()
        self.seats: dict[str, Seat] = {}
        self.admin: Castle | None = None
        self.game_id: int | None = None
        self.floors = 0
        self.private_log: list[dict] = []
        self.phase_notes: list[str] = []      # harness-level problems (phases that got stuck, etc.)
        self.corrections: list[str] = []      # impulse reviews where the moderator found a problem
        self.rulings: list[str] = []          # questions put to the moderator, with the answer
        self.reviews = 0
        self.system_blocks: list[dict] = []
        tools = TOOL_SCHEMAS + [NEGOTIATION_TOOL]
        ask = next(t for t in tools if t["name"] == "ask_player")
        ask["input_schema"]["properties"]["faction"]["enum"] = MAJORS + ["moderator"]
        self.tools = tools
        self._asking: set[str] = set()
        self.winner: str | None = None        # the moderator's 'VICTORY: …' line, once someone has won
        self.resumed = False                  # PLAYTEST_RESUME: continuing a game an earlier run left unfinished
        self.resume_hint: str | None = None   # told to every seat during the phase the run resumes in

    # ── setup ───────────────────────────────────────────────────────────────
    def setup(self) -> None:
        cfg = self.cfg
        self.tx.info(f"Target: {cfg.base_url}  players={cfg.player_model}  moderator={cfg.moderator_model}")
        self.admin = Castle(cfg.base_url, "admin", self.tx)
        self.admin.login(cfg.admin_email, cfg.admin_password)
        me = self.admin.get("/me")
        if me.get("role") != "admin":
            raise CastleError(f"{cfg.admin_email} is not an admin on {cfg.base_url} (role={me.get('role')})")
        existing = self.admin.get("/games/all", log=False)
        found = next((x for x in existing if x.get("name") == cfg.game_name and x.get("game_type_code") == "pip"),
                     None) if isinstance(existing, list) else None
        if found and not cfg.resume:
            raise AlreadyRan(f"A PIP game called '{cfg.game_name}' already exists, so this run was already done. "
                             "To launch a new playtest, change PLAYTEST_GAME_NAME; to continue that game, set "
                             "PLAYTEST_RESUME=1.")
        if found and found.get("status") == "completed":
            raise AlreadyRan(f"The PIP game '{cfg.game_name}' is already finished; nothing to resume.")
        if cfg.resume and not found:
            raise AlreadyRan(f"PLAYTEST_RESUME is set but there is no PIP game called '{cfg.game_name}' to resume.")
        for seat in MAJORS + ["moderator"]:
            email = cfg.bot_email(seat)
            r = self.admin.post("/api/users/", {"first_name": "PIP Bot", "last_name": POWER_NAMES[seat].split(" (")[0],
                                                "email": email, "password": cfg.bot_password, "role": "player"},
                                api_root="", log=False)   # never print a password to the logs
            if "error" in r and "already registered" not in str(r.get("detail")):
                raise CastleError(f"Could not create bot account {email}: {r}")
            if "error" in r and cfg.bot_password_random:
                # The bot exists from an earlier run: give it this run's random password.
                users = self.admin.get("/api/users/", log=False, api_root="")
                uid = next((u.get("id") for u in users if isinstance(u, dict) and (u.get("email") or "").lower() == email.lower()), None) \
                    if isinstance(users, list) else None
                if uid is None:
                    raise CastleError(f"Bot account {email} exists but could not be found to reset its password")
                rr = self.admin.put(f"/api/users/{uid}", {"password": cfg.bot_password}, api_root="", log=False)
                if isinstance(rr, dict) and "error" in rr:
                    raise CastleError(f"Could not reset the password of bot account {email}: {rr}")
            c = Castle(cfg.base_url, seat, self.tx)
            try:
                c.login(email, cfg.bot_password)
            except CastleError as exc:
                raise CastleError(f"{exc}. If the account already existed with another password, "
                                  f"change PLAYTEST_BOT_PASSWORD or reset that user's password.") from exc
            self.seats[seat] = Seat(seat, c, self.board)
            time.sleep(1)
        if found:
            self._attach(found["id"])
            return
        players = [{"faction": s, "user_id": self.seats[s].c.user_id} for s in MAJORS + ["moderator"]]
        g = self.admin.post("/games", {"game_type_code": "pip", "name": cfg.game_name, "max_turns": 6, "players": players})
        if g.get("error") == 409:
            raise AlreadyRan(f"A PIP game called '{cfg.game_name}' already exists, so this run was already done. "
                             "To launch a new playtest, change PLAYTEST_GAME_NAME.")
        if "error" in g:
            raise CastleError(f"Could not create the game: {g}")
        self.game_id = g["id"]
        for s in self.seats.values():
            s.c.game_id = self.game_id
            s.ask_handler = self.ask
            s.private_handler = self.deliver_private
        self.admin.game_id = self.game_id
        self.tx.info(f"Game created: id={self.game_id} name='{cfg.game_name}' → {cfg.base_url}/castle")
        # Seed what the browser would seed on first load (see tools/board docs).
        gv = g.get("game_variables") or {}
        seed: dict = {}
        if not gv.get("pip_markers"):
            seed["pip_markers"] = self.board.initial_markers()
        if not gv.get("pip_minors"):
            seed["pip_minors"] = {k: {"infl": dict(v), "resolved": False, "control": None, "init": dict(v)}
                                  for k, v in MINOR_INIT.items()}
        if seed:
            r = self.mod.c.patch(self.mod.c.g("/variables"), {"game_variables": seed}, {"faction": "moderator"})
            if "error" in r:
                raise CastleError(f"Could not seed the board: {r}")
        span = "Turn 1" if cfg.last_turn == 1 else f"Turns 1 to {cfg.last_turn}" if cfg.last_turn < 6 else "the whole game"
        self.mod.c.message(f"🤖 Automated playtest: five AI players and an AI moderator will play {span}. "
                           "Each player applies the rules; reports for the designer will be posted at the end.", "moderator")

    def _attach(self, game_id: int) -> None:
        """PLAYTEST_RESUME: take the seats of the existing game with the bot accounts."""
        self.game_id = game_id
        self.admin.game_id = game_id
        for s in self.seats.values():
            s.c.game_id = game_id
            s.ask_handler = self.ask
            s.private_handler = self.deliver_private
        g = self.mod.c.game()
        seated = {p.get("faction"): p.get("user_id") for p in g.get("players", [])}
        wrong = [f for f in MAJORS + ["moderator"] if seated.get(f) != self.seats[f].c.user_id]
        if wrong:
            raise CastleError(f"Cannot resume '{self.cfg.game_name}': these seats are not held by the bot accounts: {wrong}")
        self.resumed = True
        self.tx.info(f"Resuming game id={game_id} name='{self.cfg.game_name}' at Turn {g.get('current_turn')}")

    def resume_point(self) -> tuple[int, str | None]:
        """Where an interrupted run stopped: the last '▶ Turn N · Phase: X' it posted, unless the turn has
        moved on since (then the start of the current turn)."""
        g = self.mod.c.game()
        cur = g.get("current_turn") or 1
        log = self.mod.c.get(self.mod.c.g("/log"), log=False)
        last = None
        for e in (log if isinstance(log, list) else []):
            txt = ((e.get("action_data") or {}).get("text") or "")
            if txt.startswith("▶ Turn ") and " · Phase: " in txt:
                head, _, phase = txt[2:].partition(" · Phase: ")
                try:
                    last = (int(head.split()[1]), phase.strip())
                except (IndexError, ValueError):
                    continue
        if not last or last[0] != cur:
            return cur, None
        return last

    @property
    def mod(self) -> Seat:
        return self.seats["moderator"]

    def build_context(self) -> None:
        his = load_his_rules(self.cfg.rules_url, self.cfg.output_dir)
        if not self.cfg.his_full:
            his = trim_his_rules(his)
        aid = load_pip_aid()
        cards = self.admin.get("/cards", {"game_type": "pip"}, log=False)
        if not isinstance(cards, list) or not cards:
            raise CastleError(f"Could not load the PIP card catalogue: {cards}")
        card_lines = []
        for cd in cards:
            align = cd.get("aligned_faction") or (cd.get("home_card_faction") if not cd.get("is_home_card") else None)
            kind = f"HOME card of {cd.get('home_card_faction')}" if cd.get("is_home_card") else f"aligned: {align or 'neutral'}"
            card_lines.append(f"{cd.get('card_natural_id')} | {cd.get('name')} | CP {cd.get('ops_value')}"
                              f"{' (edict CP ' + str(cd['ops_value_headline']) + ')' if cd.get('ops_value_headline') else ''}"
                              f" | {kind} | type {cd.get('card_type')} | deck {cd.get('deck_type')} | from turn "
                              f"{cd.get('available_from_turn')}{' if ' + cd['available_condition'] if cd.get('available_condition') else ''}"
                              f" | after event: {cd.get('after_event_action')}\n   {(cd.get('description') or '').strip()}")
        big = (COMMON + "\n\n=== PIP PLAYER AID v5.7 (overrides HIS) ===\n" + aid
               + "\n\n=== PIP CARD CATALOGUE (all cards; ids, CP, alignment, event text) ===\n" + "\n".join(card_lines)
               + "\n\n=== " + self.board.describe()
               + "\n\n=== HERE I STAND RULES (2023 living rules, extracted from the PDF; layout may be imperfect) ===\n" + his)
        # One hour, not five minutes: an agent's next turn often comes more than five minutes later
        # (other seats play in between), and rewriting this block costs far more than reading it.
        self.system_blocks = [{"type": "text", "text": big, "cache_control": {"type": "ephemeral", "ttl": "1h"}}]
        self.tx.info(f"Agent context: {len(big):,} characters (~{len(big)//4:,} tokens), {len(cards)} cards")

    # ── running agents ──────────────────────────────────────────────────────
    def _runner(self, seat: str) -> AgentRunner:
        role = MODERATOR_ROLE if seat == "moderator" else player_role(seat)
        system = self.system_blocks + [{"type": "text", "text": role}]
        model = self.cfg.moderator_model if seat == "moderator" else self.cfg.player_model
        effort = (self.cfg.moderator_effort if seat == "moderator" else self.cfg.player_effort) or None
        return AgentRunner(self.client, model, system, self.tools, self.budget, self.tx, seat, self.cfg.max_agent_steps,
                           max_tokens=self.cfg.max_output_tokens, effort=effort)

    def floor(self, seat: str, instruction: str, include_state: bool = True) -> str:
        self.floors += 1
        if self.floors > self.cfg.max_floor_calls:
            raise FloorLimit(f"floor limit reached ({self.cfg.max_floor_calls})")
        s = self.seats[seat]
        parts = [f"GAME: Primus Inter Pares, CASTLE game id {self.game_id}. You are "
                 f"{'the MODERATOR' if seat == 'moderator' else POWER_NAMES[seat]}."]
        if s.notebook:
            parts.append("YOUR NOTEBOOK:\n" + s.notebook)
        if s.inbox:
            parts.append("PRIVATE MESSAGES RECEIVED:\n" + "\n".join(s.inbox))
            s.inbox.clear()
        parts.append("PUBLIC JOURNAL SINCE YOUR LAST TURN:\n"
                     + s.log_text(200 if seat == "moderator" else 60, s.last_log_seq))
        if include_state:
            parts.append("CURRENT STATE:\n" + s.state_text())
            if seat != "moderator":
                parts.append("YOUR HAND:\n" + s.hand_text())
        if self.resume_hint:
            parts.append("NOTE: " + self.resume_hint)
        parts.append("YOUR TASK NOW:\n" + instruction)
        self.tx.info(f"floor #{self.floors} → {seat}: {instruction.splitlines()[0][:150]}")
        try:
            out = self._runner(seat).run("\n\n".join(parts), s.execute)
        except (BudgetExceeded, FloorLimit):
            raise
        except Exception as exc:   # e.g. an API error: lose this floor, not the whole phase
            self.note(f"{seat}'s turn failed: {exc.__class__.__name__}: {str(exc)[:300]}")
            out = f"(turn failed: {exc.__class__.__name__})"
        s.last_log_seq = s.max_log_seq()
        return out

    def ask(self, asker: str, faction: str, question: str) -> str:
        if faction not in self.seats or faction == asker:
            return "Invalid target."
        if faction in self._asking:
            return f"{faction} is already answering another question; decide or ask later."
        self._asking.add(faction)
        saved = self.seats[faction].ask_handler
        self.seats[faction].ask_handler = None          # no nested questions
        try:
            who = "the moderator" if asker == "moderator" else POWER_NAMES[asker]
            instr = (f"{who} asks you, and it is your decision right now:\n\"{question}\"\n"
                     "Decide as your power would. If the decision requires an action (dice, card, board edit), do it "
                     "with your tools. Then call done with your answer, stated clearly (it is passed back to them).")
            if faction == "moderator":
                instr = (f"{who} asks the moderator for a ruling or a procedure:\n\"{question}\"\nAnswer citing the rule. "
                         "Record genuine rules gaps with report_issue. Then call done with your ruling.")
            answer = self.floor(faction, instr)
            if faction == "moderator":
                # Rulings are public at a real table, and they are what the error tally counts.
                self.rulings.append(f"{who}: {question[:300]} → {answer[:500]}")
                self.mod.c.message(f"⚖️ RULING for {who}\nQ: {question[:600]}\nA: {answer[:1500]}", "moderator")
            return f"{faction} answers: " + answer
        finally:
            self.seats[faction].ask_handler = saved
            self._asking.discard(faction)

    def deliver_private(self, sender: str, to: str, text: str) -> str:
        self.seats[to].inbox.append(f"[private from {POWER_NAMES[sender]}] {text}")
        self.private_log.append({"from": sender, "to": to, "text": text, "t": time.strftime("%H:%M:%S")})
        self.tx.agent(sender, f"private→{to}", text)
        return "Delivered."

    def negotiate(self, a: str, b: str, context: str) -> None:
        self.seats[a].allow_private_to = {b}
        self.seats[b].allow_private_to = {a}
        finals = {a: False, b: False}
        start = len(self.private_log)
        try:
            for rnd in range(self.cfg.negotiation_rounds):
                for me, other in ((a, b), (b, a)):
                    sent_before = len(self.private_log)
                    # The whole thread, both ways: an agent forgets what it sent itself
                    # otherwise (each floor is a fresh conversation).
                    thread = [p for p in self.private_log[start:] if {p["from"], p["to"]} == {a, b}]
                    self.seats[me].inbox.clear()
                    so_far = "\n".join(f"- {'YOU' if p['from'] == me else POWER_NAMES[p['from']]}: {p['text']}"
                                        for p in thread) or "(nothing said yet)"
                    out = self.floor(me, (
                        f"NEGOTIATION SO FAR (oldest first):\n{so_far}\n\n"
                        f"SECRET NEGOTIATION with {POWER_NAMES[other]} ({context}). Round {rnd + 1} of at most "
                        f"{self.cfg.negotiation_rounds}. Use send_private to talk to them (only they see it). Be concrete "
                        "about terms (cards, spaces, VP, wars, alliances, leaders, the Duchy of Apulia...). When you think the "
                        "deal is settled (or there is no deal), start your done summary with 'FINAL:' followed by the exact "
                        "terms as you understand them."), include_state=(rnd == 0))
                    finals[me] = out.strip().upper().startswith("FINAL")
                    if finals[a] and finals[b] and len(self.private_log) == sent_before:
                        return
                if finals[a] and finals[b]:
                    return
        finally:
            self.seats[a].allow_private_to = set()
            self.seats[b].allow_private_to = set()

    # ── helpers on server state ─────────────────────────────────────────────
    def gv(self) -> dict:
        return (self.mod.c.game().get("game_variables") or {})

    def t1(self) -> dict:
        return self.gv().get("pip_turn1") or {}

    def note(self, msg: str) -> None:
        self.phase_notes.append(msg)
        self.tx.info("HARNESS NOTE: " + msg)

    # ── Turn 1 phases ───────────────────────────────────────────────────────
    # What Byzantium weighs before Civitate. Asked by the harness, not left to the moderator's
    # wording: in Agents Game 003 Byzantium declined without the stakes in front of it.
    CIVITATE_BYZANTIUM = (
        "BATTLE OF CIVITATE (PIP aid, Turn 1 Opening, point 1), before the battle: YOUR DECISION. Robert Guiscard "
        "and 2 mercenaries are marching from Melfi on Civitate, where the HRE's regulars guard Pope Leo IX, your ally. "
        "Only you may try to intercept, from Bari with the units you have there (HIS 13.2: 2d6 plus the best Battle "
        "Rating of a leader in the formation; 9 or more succeeds; with no leader you need 9 on 2d6, about 28%). If it "
        "succeeds, they join the defence of Civitate: more dice for the defenders, and they may be lost in the battle.\n"
        "At stake: if the Pope is captured or killed, the Schism happens at once (mutual excommunication, Byzantium "
        "turns Orthodox) and the Byzantine-Papal alliance is dissolved; the first limited diplomacy is then between the "
        "Papacy and Normandy, and the Duchy of Apulia can no longer go to Byzantium (only to a Catholic Byzantium). If "
        "the Pope is safe, the Pope negotiates with you, and he may name you Duke of Apulia. If you fail or decline, "
        "the HRE may try to avoid battle, and a successful avoid hands the Pope to Normandy at once.\n"
        "Decide in your own interest. To attempt, roll now with roll_dice (count 2, comment 'Byzantine interception "
        "from Bari to Civitate, +<leader BR>'); do NOT move the units yourself: the moderator places them if the roll "
        "succeeds. Then call done starting 'INTERCEPT: <dice> + <modifier> = <total>' or 'DECLINE: <your reason>'.")

    def phase_civitate(self) -> None:
        byz = None
        for attempt in range(3):
            if self.t1().get("step") != "civitate":
                return
            if byz is None:
                byz = self.floor("byzantium", self.CIVITATE_BYZANTIUM)
            self.floor("moderator", (
                "PHASE: BATTLE OF CIVITATE (PIP aid, 'Turn 1 Opening', point 1). Run it now as the referee:\n"
                "1. Ask Normandy (ask_player) to move Robert Guiscard plus 2 mercenaries from Melfi to Civitate with "
                "edit_board, and to say whether it keeps or plays its two pre-game cards (Leadership, Favorable Terrain).\n"
                "2. Only Byzantium may attempt an interception (HIS 13.2). It has ALREADY decided and, if it tried, rolled "
                f"(see the journal); do not ask it again. Its answer: \"{byz[:600]}\". Check the roll and the modifier; "
                "on 9 or more, place the intercepting formation in Civitate with edit_board.\n"
                "3. If Byzantium failed or declined, the HRE may try to avoid battle (HIS 13.3): ask it, telling it that a "
                "successful avoid captures the Pope at once (Schism) while its own units escape.\n"
                "4. Otherwise run the field battle per HIS: each side rolls its own dice through ask_player; Normandy may "
                "play Favorable Terrain before the roll and/or Leadership after it (play_card by Normandy).\n"
                "5. Decide the outcome: A = Pope captured, B = Pope killed, C = Pope safe. Then call castle_post "
                "'/pip/turn1/civitate' with body {\"outcome\": \"A\"|\"B\"|\"C\"}.\n"
                "6. Make sure the board shows the result (casualties, captured leader in a dungeon via set_variable "
                "pip_dungeons, retreats). The server applies the Schism flag and Normandy's VP for a killed Pope itself.\n"
                + (f"\nPrevious attempt did not finish this step (attempt {attempt + 1})." if attempt else "")))
        self.note("Civitate did not complete after 3 attempts")

    def phase_limited_diplomacy(self, n: int) -> None:
        key = f"diplo{n}"
        step = f"ltd_diplo_{n}"
        if self.t1().get("step") != step:
            return
        d = self.t1().get(key) or {}
        ann, rec = d.get("announcer"), d.get("recipient")
        if not ann or not rec:
            self.note(f"Limited diplomacy {n}: announcer/recipient missing in pip_turn1.{key}: {d}")
            return
        ctx = ("Turn 1, first limited diplomacy after Civitate" if n == 1
               else "Turn 1, second limited diplomacy after the Macedonian Dynasty")
        self.negotiate(ann, rec, ctx)
        for attempt in range(4):
            t1 = self.t1()
            if t1.get("step") != step:
                return
            d = t1.get(key) or {}
            pending = [i for i in d.get("items", []) if i.get("status") == "pending"]
            if pending:
                self.floor(rec, (
                    f"LIMITED DIPLOMACY {n}: {POWER_NAMES[ann]} has announced these terms publicly: "
                    f"{short_json(pending, 3000)}\nAccept or decline each one with castle_post '/pip/turn1/respond' "
                    f"body {{\"faction\": \"{rec}\", \"item_id\": <id>, \"accept\": true|false}}."))
            elif not d.get("closed"):
                self.floor(ann, (
                    f"LIMITED DIPLOMACY {n}: you are the announcer. Publicly announce each term agreed in your secret "
                    f"negotiation with {POWER_NAMES[rec]}, one item per call: castle_post '/pip/turn1/announce' body "
                    f"{{\"faction\": \"{ann}\", \"text\": \"...\"}}. Items already announced: {short_json(d.get('items', []), 2000)}. "
                    f"When everything is announced (or there is nothing to announce), close the round with castle_post "
                    f"'/pip/turn1/close-diplo' body {{\"faction\": \"{ann}\"}}."))
        if self.t1().get("step") == step:
            self.note(f"Limited diplomacy {n} did not close")
            return
        accepted = [i for i in (self.t1().get(key) or {}).get("items", []) if i.get("status") == "accepted"]
        if accepted:
            self.floor("moderator", (
                f"LIMITED DIPLOMACY {n} is closed. Accepted public terms between {POWER_NAMES[ann]} and {POWER_NAMES[rec]}: "
                f"{short_json(accepted, 3000)}\nMake sure each accepted term is reflected in the game (board, pip_diplomacy, "
                "pip_dungeons, cards given...). Ask the parties to execute what is theirs to execute (ask_player); fix "
                "only what is unambiguous. Record rules questions raised by these terms with report_issue."))

    def phase_macedonian(self) -> None:
        if self.t1().get("step") != "macedonian":
            return
        for f in ("seljuk", "hre", "normandy"):
            mac = self.t1().get("macedonian") or {}
            if mac.get("phase", "discard") != "discard" or f in (mac.get("committed") or {}):
                continue
            self.floor(f, (
                "MACEDONIAN DYNASTY: CLASH OF EMPERORS (PIP aid, Turn 1 Opening, point 3). Secretly choose one card "
                "(not a Home card) to discard for your candidate: total = die + twice the card's CP; the winner's card "
                "goes to Byzantium. Commit it with castle_post '/pip/turn1/macedonian/commit' body "
                f"{{\"faction\": \"{f}\", \"card_instance_id\": <iid>}}. The server rolls when all three have committed."))
        for attempt in range(3):
            mac = self.t1().get("macedonian") or {}
            if self.t1().get("step") != "macedonian":
                break
            if mac.get("phase") == "tiebreak":
                self.floor("byzantium", (
                    f"MACEDONIAN DYNASTY tie: {short_json(mac, 1500)}\nAs Byzantium choose the winner among the tied "
                    "candidates: castle_post '/pip/turn1/macedonian/tiebreak' body {\"winner\": \"<faction>\"}."))
            elif mac.get("phase") == "gift":
                self.floor("byzantium", (
                    f"MACEDONIAN DYNASTY result: {short_json(mac, 1500)}\nByzantium must now give the winner its highest-CP "
                    "card (never a Home card; you choose among ties; it may be the card you just received). Read the options "
                    "with castle_get '/pip/turn1/gift-options' and give with castle_post '/pip/turn1/macedonian/gift' "
                    "body {\"card_instance_id\": <iid>}."))
            elif mac.get("phase") == "discard":
                missing = [f for f in ("seljuk", "hre", "normandy") if f not in (mac.get("committed") or {})]
                for f in missing:
                    self.floor(f, "MACEDONIAN DYNASTY: you have not committed your card yet. Commit it now with "
                                  f"castle_post '/pip/turn1/macedonian/commit' body {{\"faction\": \"{f}\", \"card_instance_id\": <iid>}}.")
        if self.t1().get("step") == "macedonian":
            self.note("Macedonian Dynasty did not complete")
            return
        self.floor("moderator", (
            "The Macedonian Dynasty has been resolved by the server (see pip_turn1.macedonian and the journal). Check the "
            "new emperor's effects in the PIP aid table (wars declared, negotiations, unrest in Nicomedia, extra card, "
            "Patriarch committed, Court Intrigues, extra build cost...). Verify what the server applied and apply the rest "
            "(pip_diplomacy, board edits), asking the powers involved when a choice is theirs."))

    def phase_spring(self, turn: int = 1) -> None:
        for f in MAJORS:
            self.floor(f, (
                "SPRING DEPLOYMENT (HIS 10, PIP aid sequence step 3): you may move one formation from your capital "
                "along a line of communication, per the rules, using edit_board. New leaders due this turn enter play now "
                "(if their entry space is not yours, the nearest controlled space). You may also decline. Update your "
                "notebook with your plan for the turn."))
        self.floor("moderator", (
            "SPRING DEPLOYMENT is over. Check every deployment for legality, and check that the leaders due to enter on "
            f"Turn {turn} (rotation table) are on the map, and that leaders whose time is up have left; enter or remove "
            "them yourself if nobody did (edit_board add/remove)."))

    def phase_edicts(self) -> None:
        ed = self.mod.c.get(self.mod.c.g("/pip/edicts"))
        if not isinstance(ed, dict) or ed.get("status") in (None, "skipped"):
            self.mod.c.post(self.mod.c.g("/pip/edicts/start"), None, {"faction": "moderator"})
        for f in MAJORS:
            ed = self.mod.c.get(self.mod.c.g("/pip/edicts"))
            sub = next((s for s in ed.get("submissions", []) if s.get("faction") == f), {}) if isinstance(ed, dict) else {}
            if sub.get("has_submitted") or (isinstance(ed, dict) and ed.get("status") not in ("pending", None)):
                continue
            self.floor(f, (
                "EDICT PHASE (PIP aid, sequence step 4): secretly pick ONE card from your hand as your edict (main deck, "
                "not a Home card). All are revealed at once and resolved from highest to lowest CP; only the event fires, "
                "never the CP, unless the event grants CP; an edict whose requirement is unmet is discarded. Submit with "
                f"castle_post '/pip/edicts/submit' body {{\"card_instance_id\": <iid>}} params {{\"faction\": \"{f}\"}}."))
        stuck = 0
        last = None
        pending_rounds = 0
        for i in range(30):
            ed = self.mod.c.get(self.mod.c.g("/pip/edicts"))
            if not isinstance(ed, dict) or ed.get("status") in ("completed", "skipped"):
                return
            if ed.get("status") == "pending":
                missing = [s["faction"] for s in ed.get("submissions", []) if not s.get("has_submitted")]
                pending_rounds += 1
                self.note(f"Edicts still pending; missing: {missing}")
                if pending_rounds > 2:
                    self.note("Giving up on the edict phase (submissions never completed)")
                    return
                for f in missing:
                    self.floor(f, "EDICT PHASE: you have not submitted your edict yet. Submit it now with castle_post "
                                  f"'/pip/edicts/submit' body {{\"card_instance_id\": <iid>}} params {{\"faction\": \"{f}\"}}.")
                continue
            cur = (ed.get("current_faction"), ed.get("current_kind"), ed.get("current_index"))
            stuck = stuck + 1 if cur == last else 0
            last = cur
            if stuck >= 2:
                self.floor("moderator", f"The edict phase seems stuck at {short_json(ed, 3000)}. Find out why, record "
                                        "the problem with report_issue, and unstick it if the rules allow (ask the player).")
                if stuck >= 3:
                    self.note("Edict phase stuck; moving on")
                    return
                continue
            f, kind = ed.get("current_faction"), ed.get("current_kind")
            if f not in MAJORS:
                self.note(f"Edict phase: unexpected current faction {f}")
                return
            if kind == "cancel":
                instr = ("EDICT RESOLUTION: your edict is a cancellation card and resolves now, before the events. Choose "
                         "which revealed edict to cancel: castle_post '/pip/edicts/cancel' body {\"target_submission_id\": "
                         "<id>, \"restore\": false} (Witchcraft may instead restore a cancelled edict with restore true).")
            else:
                instr = ("EDICT RESOLUTION: it is your edict's turn to resolve. If its event can be applied, resolve it "
                         "with castle_post '/pip/edicts/play-current' body {\"notes\": \"...\"} (add pip_disposition / "
                         "pip_target when relevant) and THEN apply the event's effects yourself (board, dice, variables). "
                         "If the requirement is not met, or it is a combat card, discard it with castle_post "
                         "'/pip/edicts/discard-current' body {\"notes\": \"why\"}.")
            self.floor(f, instr + f"\nRevealed edicts: {short_json(ed.get('submissions'), 3000)}")
        self.note("Edict phase hit the iteration cap")

    def phase_actions(self, review_every: int = 5, max_impulses: int = 80) -> None:
        pending: list[tuple[str, int, str]] = []   # impulses the moderator has not reviewed yet
        try:
            self._action_impulses(review_every, max_impulses, pending)
        finally:
            if review_every and pending:
                self._review_impulses(pending)

    def _review_impulses(self, pending: list) -> None:
        """One moderator review of the impulses played since the last one."""
        self.reviews += 1
        lines = "\n".join(f"- {POWER_NAMES[f]}, impulse {n}: \"{s[:900]}\"" for f, n, s in pending)
        first, last = pending[0][1], pending[-1][1]
        span = f"impulse {first}" if first == last else f"impulses {first}-{last}"
        verdict = self.floor("moderator", (
            f"REVIEW of {span}. The players' own summaries:\n{lines}\n"
            "Check each impulse's legality against the journal and the map (CP spent vs card value, movement and "
            "passes, line of communication, combat and siege procedure, event text applied correctly, VP). If all is "
            "fine, call done with 'OK'. If not, publicly explain each problem citing the rule, fix it when the fix is "
            "unambiguous, ask the player otherwise, record it with report_issue, and call done with 'PROBLEM: ' "
            "followed by one line per wrong impulse saying what was wrong."))
        if verdict.strip().upper().startswith("PROBLEM"):
            self.corrections.append(f"{span}: {verdict[:600]}")
        pending.clear()

    def _action_impulses(self, review_every: int, max_impulses: int, pending: list) -> None:
        impulse = 0
        idx = 0
        idle = {f: 0 for f in MAJORS}
        while impulse < max_impulses:
            g = self.mod.c.game()
            passed = {p["faction"]: p.get("passed_current_turn") for p in g.get("players", [])}
            active = [f for f in MAJORS if not passed.get(f)]
            if not active:
                return
            f = MAJORS[idx % len(MAJORS)]
            idx += 1
            if passed.get(f):
                continue
            impulse += 1
            seq_before = self.mod.max_log_seq()
            summary = self.floor(f, (
                f"ACTION PHASE, impulse {impulse} (yours). Play exactly ONE card: as an event, or for CP spent on the "
                "actions in the PIP aid's action table (and HIS). Apply every effect yourself: edit_board for moves, "
                "control, units; roll_dice for combat, sieges, debates...; set_variable for other systems. When another "
                "power has a decision (interception, avoid battle, withdrawal, response or combat cards, retreat), use "
                "ask_player. If you need a ruling, ask_player 'moderator'. You may commit a religious leader after playing "
                "a card. If you have nothing worth playing and the rules let you, pass with pass_turn instead (the server "
                "enforces the admin-rating limit and cards that must be played). Still-active powers: "
                f"{active}."))
            if self.mod.max_log_seq() == seq_before:
                idle[f] += 1
                if idle[f] >= 2:
                    self.note(f"{f} did nothing in two impulses; forcing a pass attempt")
                    r = self.seats[f].execute("pass_turn", {})
                    if '"error"' in r or "'error'" in r:
                        self.note(f"Forced pass for {f} refused ({r[:200]}); stopping the action phase")
                        return
            else:
                idle[f] = 0
            self.resolve_pauses()
            if review_every:
                pending.append((f, impulse, summary))
                if len(pending) >= review_every:
                    self._review_impulses(pending)
        self.note(f"Action phase stopped at the impulse cap ({max_impulses})")

    def resolve_pauses(self, winter: bool = False) -> None:
        """Let the powers resolve an open Papal Conclave (simple or reformed) or
        Romanos IV's unrest picks. These can open in Winter or mid-turn (a ruler
        killed by an event, a Pope dying); in Winter the Turn 2 deal waits for them."""
        for attempt in range(8):
            gv = self.gv()
            conc = gv.get("pip_conclave") or {}
            rom = gv.get("pip_romanos") or {}
            if conc.get("active") and conc.get("mode") == "simple" and conc.get("chooser") in MAJORS:
                self.floor(conc["chooser"], (
                    f"PAPAL ELECTION (simple procedure): the Pope died and you won the roll, so you choose. State: "
                    f"{short_json(conc, 2000)}\nChoose the new Pope among the candidates, in your own interest, with "
                    "castle_post '/pip/conclave/choose' body {\"pope_key\": \"<candidate>\"}."))
            elif conc.get("active") and conc.get("mode") == "complex":
                sub = conc.get("sub")
                if sub in ("setup", "reroll"):
                    undeclared = [p for p in MAJORS if conc.get("simoniac") and sub == "setup"
                                  and not (conc.get("declared") or {}).get(p)]
                    for p in undeclared:
                        self.floor(p, (
                            "PAPAL CONCLAVE (reformed), Simoniac Conclave: decide in secret how many cards you discard "
                            "for +1 die each (0 is fine): castle_post '/pip/conclave/declare' body {\"power\": "
                            f"\"{p}\", \"count\": N}}. Dice so far: {short_json(conc.get('dice'), 500)}"))
                    r = self.mod.c.post(self.mod.c.g("/pip/conclave/roll"))
                    if isinstance(r, dict) and "error" in r:
                        self.note(f"Conclave roll refused: {r}")
                        return
                else:   # assign: every power with votes assigns them, in secret
                    votes = conc.get("votes") or {}
                    for p in [p for p in MAJORS if votes.get(p) and p not in (conc.get("assign") or {})]:
                        self.floor(p, (
                            f"PAPAL CONCLAVE (reformed): you rolled {votes[p]} vote(s). Assign ALL of them among the "
                            f"candidates {conc.get('candidates')}, concentrated or split as you wish, in your own "
                            "interest; every power assigns in secret and all are revealed together, and a candidate "
                            "needs more than half of the votes cast (otherwise the dice are rolled again). Votes rolled: "
                            f"{short_json(votes, 400)}. Use castle_post '/pip/conclave/assign' body {{\"power\": "
                            f"\"{p}\", \"allocation\": {{\"<candidate>\": n, ...}}}}."))
            elif conc.get("active"):
                self.floor("moderator", f"A Papal Conclave is open in a state the harness does not drive: "
                                        f"{short_json(conc, 2000)}. Resolve it per the rules and record the problem "
                                        "with report_issue.")
            elif rom.get("active"):
                pickers = [p for p in (rom.get("pickers") or []) if p not in (rom.get("picks") or {})]
                for p in pickers:
                    markers = self.gv().get("pip_markers") or []    # re-read: an earlier pick took a key
                    unrest = {m.get("city") for m in markers if m.get("kind") == "unrest"}
                    eligible = sorted({m["city"] for m in markers if m.get("kind") == "control" and m.get("power") == "byzantium"
                                       and (self.board.cities.get(m.get("city")) or {}).get("shape") == "key" and m["city"] not in unrest})
                    self.floor(p, ("ROMANOS IV accession: choose ONE Byzantine-controlled key to put in unrest (the "
                                   "unrest goes in even if the key holds units; choices are public, and a key already "
                                   f"taken cannot be chosen). State: {short_json(rom, 2000)}\nEligible keys: "
                                   f"{json.dumps(eligible)}\nUse castle_post '/pip/romanos/pick' body "
                                   f"{{\"faction\": \"{p}\", \"city\": \"<key id>\"}}."))
            elif winter and gv.get("pip_deal_pending"):
                self.floor("moderator", f"Turn 2's deal is held ({short_json(gv.get('pip_deal_pending'), 500)}) but no "
                                        "Conclave or Romanos pick is open. Find out why, record it with report_issue, and "
                                        "unstick it if you can.")
                return
            else:
                return
        self.note("A Conclave or Romanos pick was still open after 8 rounds")

    def phase_winter(self, turn: int = 1) -> None:
        nxt = turn + 1
        advanced = lambda g: g.get("status") == "completed" or (g.get("current_turn") or 1) >= nxt
        last = turn >= 6
        for attempt in range(2):
            g = self.mod.c.game()
            if advanced(g):
                if g.get("status") == "completed":
                    return
                self.resolve_pauses(winter=True)
                if not self.gv().get("pip_deal_pending"):
                    self.sync_vp()
                    self.floor("moderator", (
                        f"Turn {nxt} has started and its hands are dealt. Check that Winter left the game consistent "
                        "(hand sizes, VP, rulers, Pope, units). CASTLE's browser places some counters that the harness "
                        "does not: put each new ruler (successor) on the map in his capital with edit_board add, take dead "
                        "rulers' counters off, and seat the Pope in Rome if needed. Record anything wrong with report_issue, "
                        "then call done."))
                    self.sync_vp()
                    return
                continue
            verdict = self.floor("moderator", (
                f"WINTER PHASE of Turn {turn} (PIP aid 'Winter Phase', 18 steps). The server does these automatically when "
                "you call castle_post '/advance-turn': VP recap, turn advance, removing plunder markers, uncommitting "
                "religious leaders, resetting resolved minors, cancelling major-power alliances, ruler mortality, opening a "
                "Papal Conclave or Romanos IV picks when needed, reshuffling the discard pile, recomputing hand sizes and "
                f"dealing Turn {nxt} hands. Everything else is for you and the players BEFORE advancing: removing loaned "
                "squadrons and Harald Hardrada, disbanding mercenaries (dice), returning naval units to ports and land "
                "units/leaders to fortified spaces (attrition), adding 1 regular to each friendly-controlled capital, plague, "
                "trade routes, Madrasas and Cathedrals (Cathedral VP counts itself from the map: never add it), stem and Pentarchy VP. Ask each power for its choices with "
                "ask_player, or do the unambiguous ones yourself.\n"
                "Step 15, VICTORY CHECK (PIP aid, Victory): 25 VP or more (most VP wins, ties broken by the previous turn); "
                "from Turn 4, domination (at least 5 VP ahead of everyone); the automatic victories. "
                + ("This is the last turn: after Winter the player with the most VP wins (time limit). " if last else "")
                + "If someone has won, announce it publicly, do NOT advance the turn, and start your done summary with "
                "'VICTORY: <power> (<how>)'. Otherwise call castle_post '/advance-turn' ONCE (if it reports an error, read "
                "the state first: a slow advance may already have gone through)"
                + (" — on this last turn it ends the game; still announce the time-limit winner and start your done "
                   "summary with 'VICTORY: <power> (time limit)'" if last else "")
                + ". Do not resolve a Conclave or Romanos IV pick yourself: the harness will hand those to the powers "
                "concerned." + ("\nA previous attempt did not advance the turn; continue from the current state." if attempt else "")))
            if verdict.strip().upper().startswith("VICTORY"):
                self.winner = verdict.strip()[:300]
                return
        g = self.mod.c.game()
        if not advanced(g) and not self.winner:
            # The moderator did the Winter chores but never advanced (Game 005, Turn 2). A short, focused
            # request first; then the harness advances itself unless someone may have won.
            verdict = self.floor("moderator", (
                f"The Winter of Turn {turn} is not finished: the turn has not advanced. Look only at what is still "
                "missing in the journal, do it, then do the victory check. If nobody has won, call castle_post "
                "'/advance-turn' now, once. If someone has won, do not advance and start your done summary with "
                "'VICTORY: <power> (<how>)'."), include_state=False)
            if verdict.strip().upper().startswith("VICTORY"):
                self.winner = verdict.strip()[:300]
                return
            g = self.mod.c.game()
            if not advanced(g):
                vps = {p.get("faction"): int(p.get("current_vp") or 0) for p in g.get("players", []) if p.get("faction") in MAJORS}
                top = max(vps.values() or [0])
                if top >= 25 or last:
                    self.note(f"Winter of Turn {turn}: the moderator did not advance and someone may have won "
                              f"(VP {vps}); the harness did not advance it either")
                else:
                    r = self.mod.c.post(self.mod.c.g("/advance-turn"), {}, {"faction": "moderator"})
                    self.note(f"Winter of Turn {turn}: the moderator did not advance the turn; the harness did "
                              f"({'ok' if not (isinstance(r, dict) and 'error' in r) else r})")
                    self.mod.c.message(f"🤖 Harness: the moderator did not end Winter of Turn {turn}; the harness "
                                       "advanced the turn (no one has 25 VP).", "moderator")
        g = self.mod.c.game()
        if advanced(g) and g.get("status") != "completed":
            self.resolve_pauses(winter=True)
        g = self.mod.c.game()
        if not advanced(g) or self.gv().get("pip_deal_pending"):
            self.note(f"Winter of Turn {turn} did not fully complete (turn not advanced or deal still pending)")

    # ── Turns 2-6: the Diplomacy Phase ──────────────────────────────────────
    def phase_diplomacy(self, turn: int) -> None:
        """Secret talks among all powers, then the public round on CASTLE's
        Diplomacy panel (each power in impulse order answers what it was offered
        and makes its own offers to the powers after it), then the moderator
        carries out what was agreed (PIP aid, Diplomacy Notes)."""
        start = len(self.private_log)
        rounds = max(0, self.cfg.diplomacy_rounds)
        costs = ", ".join(f"{k} {v}" for k, v in WAR_COSTS.items())
        for rnd in range(rounds):
            for f in MAJORS:
                others = [x for x in MAJORS if x != f]
                thread = [p for p in self.private_log[start:] if f in (p["from"], p["to"])]
                so_far = "\n".join(f"- {'YOU' if p['from'] == f else POWER_NAMES[p['from']]} → "
                                   f"{'YOU' if p['to'] == f else POWER_NAMES[p['to']]}: {p['text']}" for p in thread) \
                    or "(nothing said yet)"
                self.seats[f].inbox.clear()
                self.seats[f].allow_private_to = set(others)
                try:
                    self.floor(f, (
                        f"YOUR SECRET TALKS THIS TURN (oldest first):\n{so_far}\n\n"
                        f"DIPLOMACY PHASE of Turn {turn}, secret negotiations, round {rnd + 1} of {rounds}. Talk to any power "
                        "with send_private (only the addressee sees it); answer what you were sent. Be concrete: peace, "
                        "alliances for this turn, minor-power influence, captured leaders (ransom or transfer), cards, "
                        "lifting excommunications, wars you may declare. Nothing binds until it is announced publicly in "
                        "the next step. Keep your notebook up to date. Then call done."), include_state=(rnd == 0))
                finally:
                    self.seats[f].allow_private_to = set()
        self._formal_diplomacy(turn, costs)
        ph = self.mod.c.get(self.mod.c.g("/diplomacy"))
        accepted = [p for p in (ph.get("proposals") or []) if p.get("status") == "accepted"] if isinstance(ph, dict) else []
        self.floor("moderator", (
            f"The DIPLOMACY PHASE of Turn {turn} has closed. Accepted public agreements: {short_json(accepted, 4000)}\n"
            "Make sure every accepted agreement and every declaration of war is carried out in the game (pip_diplomacy, "
            "pip_dungeons, minor influence, cards given with '/cards/give', board), asking the parties to execute what is "
            "theirs (ask_player); check that each declaration of war was legal and paid. Then, per the PIP aid's Diplomacy "
            "Notes: for each leader still captive, ask the captor whether it rolls for ransom/captivity and apply the "
            "result; a power lifting an excommunication pays 1 card to the Papacy now. Record rules gaps with "
            "report_issue, then call done."))
        self.sync_vp()

    def _formal_diplomacy(self, turn: int, costs: str) -> None:
        last, same = None, 0
        for _ in range(30):
            ph = self.mod.c.get(self.mod.c.g("/diplomacy"))
            if not isinstance(ph, dict) or "error" in ph:
                self.note(f"Turn {turn} diplomacy: could not read the phase ({str(ph)[:200]})")
                return
            if ph.get("status") != "active":
                return
            f = ph.get("current_proposer_faction")
            if f not in MAJORS:
                self.note(f"Turn {turn} diplomacy: unexpected proposer {f}")
                return
            same = same + 1 if f == last else 0
            last = f
            if same >= 2:   # two floors and the round is still open: close it for them
                r = self.seats[f].c.post(self.seats[f].c.g("/diplomacy/end-round"))
                self.note(f"Turn {turn} diplomacy: {f} did not end its round; the harness ended it ({short_json(r, 200)})")
                if isinstance(r, dict) and "error" in r:
                    return
                continue
            mine = [p for p in ph.get("proposals") or [] if p.get("to_faction") == f and p.get("status") == "pending"]
            later = MAJORS[MAJORS.index(f) + 1:]
            ask = (f"Proposals made to you, answer each: {short_json(mine, 3000)}\nAnswer with castle_post "
                   "'/diplomacy/proposals/<id>/respond' body {\"accept\": true|false}. " if mine else "Nobody has made you a proposal. ")
            offer = (f"Then you may make public proposals, one per call, to the powers after you in the order ({later}): "
                     f"castle_post '/diplomacy/propose' body {{\"from_faction\": \"{f}\", \"to_faction\": \"<power>\", "
                     "\"text\": \"<exact terms>\"}}; an accepted proposal binds both sides. Finally close your round with "
                     "castle_post '/diplomacy/end-round'." if later else
                     "You are last in the order: you make no proposals, and the phase closes by itself once you have answered.")
            self.floor(f, (
                f"DIPLOMACY PHASE of Turn {turn}, public round of {POWER_NAMES[f]} (order: {MAJORS}). "
                + ("You have not finished your round yet. " if same else "") + ask + offer +
                "\nIn your round you may also declare war (HIS declarations of war; PIP: suing for peace does not exist, a "
                "war ends only by agreement): announce it with post_public, pay its CP cost by discarding cards as HIS "
                f"says, and set it with set_variable pip_diplomacy. Costs in CP per pair: {costs}. A pair not listed "
                "cannot declare war. Declaring war on a minor triggers its resolution at once (PIP aid, Minor Powers): ask the "
                "moderator to run it. Allies of this turn: set_variable pip_diplomacy '<a>:<b>' = 'allied' once agreed "
                "(alliances end in Winter)."))
        self.note(f"Turn {turn} diplomacy hit the iteration cap")

    def sync_vp(self) -> None:
        """What the browser does on every render: recompute VP from the map
        (server-side changes such as Romanos IV's unrest move them too)."""
        try:
            self.mod.push_vp(self.gv())
        except Exception as exc:
            self.tx.info(f"VP sync failed: {exc}")

    def run_phases(self, turn: int, phases: list, gates: dict) -> bool:
        """Play one turn's phases; False when the session must stop (budget, a stuck phase, a victory)."""
        for name, fn in phases:
            self.tx.info(f"===== TURN {turn} · PHASE: {name} =====")
            try:
                self.mod.c.message(f"▶ Turn {turn} · Phase: {name}", "moderator")
                self.sync_vp()
                fn()
            except (BudgetExceeded, FloorLimit) as exc:
                self.note(f"Stopped during Turn {turn} '{name}': {exc}")
                return False
            except Exception as exc:
                self.note(f"Turn {turn} phase '{name}' crashed: {exc.__class__.__name__}: {exc}")
                self.tx.info(traceback.format_exc())
            self.resume_hint = None
            gate = gates.get(name)
            if gate and not gate():
                self.note(f"Stopping the session: Turn {turn} phase '{name}' did not complete, and the next phases depend on it")
                return False
            if self.winner:
                return False
        g = self.mod.c.game()
        if g.get("status") == "completed":
            return False
        if (g.get("current_turn") or 1) <= turn:
            self.note(f"Stopping the session: Turn {turn} did not advance")
            return False
        return True

    # ── reports ─────────────────────────────────────────────────────────────
    def error_tally(self) -> str:
        """How often the agents went wrong: moderator corrections, rulings asked,
        and actions the server or the tools refused, per seat."""
        lines = [f"Moderator reviews: {self.reviews}, with a problem found: {len(self.corrections)}",
                 f"Rulings asked of the moderator: {len(self.rulings)}"]
        for seat, s in self.seats.items():
            lines.append(f"Refused actions, {seat}: {len(s.refusals)}")
        lines.append("\nCorrections:\n" + ("\n".join(f"- {c}" for c in self.corrections) or "- none"))
        lines.append("\nRulings:\n" + ("\n".join(f"- {r}" for r in self.rulings) or "- none"))
        lines.append("\nRefusals (first 8 per seat):\n" + ("\n".join(
            f"- {seat}: {r}" for seat, s in self.seats.items() for r in s.refusals[:8]) or "- none"))
        return "\n".join(lines)

    def reports(self) -> str:
        self.budget.reserve_for_reports = True
        tally = self.error_tally()
        lang = self.cfg.report_language
        try:
            final_state = self.mod.state_text()
        except Exception as exc:
            final_state = f"(could not read final state: {exc})"
        player_reports: dict[str, str] = {}
        for f in MAJORS:
            s = self.seats[f]
            privates = [p for p in self.private_log if f in (p["from"], p["to"])]
            prompt = (REPORT_PLAYER.format(language=lang, power_name=POWER_NAMES[f])
                      + "\n\nYOUR NOTEBOOK:\n" + (s.notebook or "(empty)")
                      + "\n\nISSUES YOU RECORDED:\n" + (json.dumps(s.issues, ensure_ascii=False, indent=1) or "[]")
                      + "\n\nYOUR PRIVATE NEGOTIATIONS:\n" + (json.dumps(privates, ensure_ascii=False, indent=1) or "[]")
                      + "\n\nFINAL GAME STATE:\n" + final_state[:20000]
                      + "\n\nYOUR FINAL HAND:\n" + s.hand_text())
            try:
                txt = self._runner(f).run(prompt, s.execute, use_tools=False, max_tokens=24000)
            except Exception as exc:
                txt = f"(report failed: {exc})\n\nIssues recorded:\n{json.dumps(s.issues, ensure_ascii=False, indent=1)}"
            player_reports[f] = txt
            self.tx.save(f"report_{f}.md", f"# Informe de {POWER_NAMES[f]}\n\n{txt}\n")
        all_issues = {f: self.seats[f].issues for f in self.seats}
        mod_prompt = (REPORT_MODERATOR.format(language=lang)
                      + "\n\nYOUR NOTEBOOK:\n" + (self.mod.notebook or "(empty)")
                      + "\n\nALL ISSUES RECORDED BY EVERY SEAT:\n" + json.dumps(all_issues, ensure_ascii=False, indent=1)
                      + "\n\nHARNESS NOTES (phases that got stuck, limits hit):\n" + "\n".join(self.phase_notes or ["none"])
                      + "\n\nERROR TALLY (corrections, rulings, refused actions):\n" + tally[:12000]
                      + "\n\nSERVER 5xx ERRORS:\n" + json.dumps(self.tx.server_errors[:30], ensure_ascii=False)[:8000]
                      + "\n\nFINAL GAME STATE:\n" + final_state[:20000]
                      + "\n\nPLAYER REPORTS:\n" + "\n\n".join(f"### {POWER_NAMES[f]}\n{t}" for f, t in player_reports.items())
                      + "\n\nRECENT JOURNAL:\n" + self.mod.log_text(150))
        try:
            mod_txt = self._runner("moderator").run(mod_prompt, self.mod.execute, use_tools=False, max_tokens=48000)
        except Exception as exc:
            mod_txt = f"(moderator report failed: {exc})"
        if not (mod_txt or "").strip():
            mod_txt = "(the moderator wrote no report: its answer came back empty)"
        self.tx.save("report_moderator.md", f"# Informe del moderador\n\n{mod_txt}\n")
        played = (self.mod.c.game().get("current_turn") or 1)
        full = [f"# Playtest automático de Primus Inter Pares — {'Turno 1' if played <= 1 else f'Turnos 1 a {played}'}\n",
                *( [f"Resultado: {self.winner}\n"] if self.winner else []),
                f"Partida CASTLE id {self.game_id} ('{self.cfg.game_name}') en {self.cfg.base_url}/castle\n",
                f"Jugadores: {self.cfg.player_model} · Moderador: {self.cfg.moderator_model}\n",
                "## Informe del moderador\n", mod_txt, "\n"]
        for f, t in player_reports.items():
            full += [f"## Informe de {POWER_NAMES[f]}\n", t, "\n"]
        full += ["## Hallazgos registrados (bruto)\n", "```json\n" + json.dumps(all_issues, ensure_ascii=False, indent=1) + "\n```\n",
                 "## Notas del arnés\n", "\n".join(f"- {n}" for n in self.phase_notes) or "- ninguna", "\n",
                 "## Recuento de errores\n", "```\n" + tally + "\n```\n",
                 "## Consumo de tokens\n", self.budget.summary(), "\n"]
        doc = "\n".join(full)
        self.tx.save("PLAYTEST_REPORT.md", doc)
        # Publish in the game journal so the designer can read it from CASTLE.
        try:
            self.mod.c.message("📋 MODERATOR REPORT\n\n" + mod_txt, "moderator")
            for f, t in player_reports.items():
                self.mod.c.message(f"📋 REPORT — {POWER_NAMES[f]}\n\n{t}", "moderator")
            self.mod.c.message("🧮 Error tally\n\n" + tally[:20000], "moderator")
            # The game is over, so the secret negotiations can be read by everyone.
            pairs: dict[tuple, list] = {}
            for p in self.private_log:
                pairs.setdefault(tuple(sorted((p["from"], p["to"]))), []).append(p)
            for (x, y), msgs in pairs.items():
                body = "\n\n".join(f"[{m['t']}] {POWER_NAMES[m['from']]}: {m['text']}" for m in msgs)
                self.mod.c.message(f"🤝 PRIVATE NEGOTIATION — {POWER_NAMES[x]} · {POWER_NAMES[y]}\n\n{body}"[:30000], "moderator")
            self.mod.c.message("📊 Token usage\n\n" + self.budget.summary(), "moderator")
        except Exception as exc:
            self.tx.info(f"Could not post reports to CASTLE: {exc}")
        return doc

    # ── main ────────────────────────────────────────────────────────────────
    def preflight(self) -> None:
        """Fail fast (before creating anything) if the API key or a model name is wrong."""
        for model in {self.cfg.player_model, self.cfg.moderator_model}:
            try:
                self.client.messages.create(model=model, max_tokens=5,
                                            messages=[{"role": "user", "content": "Reply with: ok"}])
            except Exception as exc:
                raise RuntimeError(f"Anthropic API check failed for model '{model}': {exc}") from exc
        self.tx.info("Anthropic API check passed")

    def run(self) -> str:
        if not self.cfg.fake_llm:
            self.preflight()
        self.setup()
        self.build_context()
        start_turn, start_phase = 1, None
        if self.resumed:
            start_turn, start_phase = self.resume_point()
            where = f"Turn {start_turn}" + (f", phase '{start_phase}'" if start_phase else ", from its first phase")
            self.resume_hint = (f"This automated session was interrupted and has just resumed at {where}. Your memory "
                                "of earlier turns is gone: read the journal and the state before acting, and do not "
                                "redo anything the journal shows as already done.")
            self.mod.c.message(f"🤖 Automated playtest resumed at {where}.", "moderator")
            self.tx.info(f"Resuming at {where}")

        def from_phase(phases: list, turn: int) -> list:
            if turn != start_turn or not start_phase:
                return phases
            names = [n for n, _ in phases]
            return phases[names.index(start_phase):] if start_phase in names else phases

        t1 = [("civitate", self.phase_civitate),
              ("limited diplomacy 1", lambda: self.phase_limited_diplomacy(1)),
              ("macedonian dynasty", self.phase_macedonian),
              ("limited diplomacy 2", lambda: self.phase_limited_diplomacy(2)),
              ("spring deployment", lambda: self.phase_spring(1)),
              ("edicts", self.phase_edicts),
              ("action phase", lambda: self.phase_actions(review_every=self.cfg.review_every)),
              ("winter", lambda: self.phase_winter(1))]
        # A phase that could not finish blocks the next ones; stop instead of spending tokens in circles.
        all_passed = lambda: all(p.get("passed_current_turn") for p in self.mod.c.game().get("players", [])
                                 if p.get("faction") in MAJORS)
        gates = {
            "civitate": lambda: self.t1().get("step") != "civitate",
            "limited diplomacy 1": lambda: self.t1().get("step") not in ("civitate", "ltd_diplo_1"),
            "macedonian dynasty": lambda: self.t1().get("step") in ("ltd_diplo_2", "done"),
            "limited diplomacy 2": lambda: self.t1().get("step") == "done",
            "action phase": all_passed,
        }
        ok = self.run_phases(1, from_phase(t1, 1), gates) if start_turn == 1 else True
        if ok:
            for turn in range(max(2, start_turn), self.cfg.last_turn + 1):
                g = self.mod.c.game()
                if self.winner or g.get("status") == "completed" or (g.get("current_turn") or 1) != turn:
                    break
                phases = [("diplomacy", lambda t=turn: self.phase_diplomacy(t)),
                          ("spring deployment", lambda t=turn: self.phase_spring(t)),
                          ("edicts", self.phase_edicts),
                          ("action phase", lambda: self.phase_actions(review_every=self.cfg.review_every)),
                          ("winter", lambda t=turn: self.phase_winter(t))]
                if not self.run_phases(turn, from_phase(phases, turn), {"action phase": all_passed}):
                    break
        if self.winner:
            self.tx.info(f"Winner: {self.winner}")
        self.tx.info("===== REPORTS =====")
        doc = self.reports()
        self.tx.info(f"Done. Reports in {os.path.abspath(self.cfg.output_dir)} and in the game journal "
                     f"(game id {self.game_id}).")
        return doc
