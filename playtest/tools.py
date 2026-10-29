"""Tools the agents can call, and their implementation against CASTLE."""
from __future__ import annotations

import copy
import json
from typing import Any, Callable

from .board import Board, apply_ops
from .castle import Castle, short_json
from .config import MAJORS, POWER_NAMES

# Keys the server owns: agents never write them directly (each has an endpoint).
SERVER_OWNED = {"pip_turn1", "pip_conclave", "pip_romanos", "pip_chivalry", "pip_retired_rulers",
                "pip_past_popes", "pip_deal_pending", "rulers", "pip_table_meta", "pip_markers"}
# VP (pip_vp_store, pip_excom) and card markers have their own tools (add_vp,
# excommunication_vp, card_marker), which only allow what the CASTLE panels allow.
WRITABLE_VARS = {"pip_trade", "pip_stems", "pip_reforms", "pip_abbeys", "pip_norman", "pip_minors",
                 "pip_religion", "pip_diplomacy", "pip_leaders_entered", "pip_dungeons", "pip_flags",
                 "ruler_modifiers", "pip_pope_seated"}
_STATE_KEYS = ["rulers", "pip_turn1", "pip_diplomacy", "pip_religion", "pip_minors", "pip_stems", "pip_reforms",
               "pip_abbeys", "pip_norman", "pip_flags", "pip_vp_store", "pip_excom", "pip_card_markers",
               "pip_dungeons", "pip_leaders_entered", "pip_pope_seated", "ruler_modifiers", "pip_trade",
               "pip_conclave", "pip_romanos", "pip_chivalry", "pip_deal_pending", "pip_table_meta"]


def _load_vp_types() -> list[dict]:
    """The VP picker's catalogue (castle-app.js PIP_VP_TYPES): the only VP an
    agent may record, exactly as a player would pick them in CASTLE."""
    import os
    import re
    path = os.path.join(os.path.dirname(__file__), "..", "frontend", "castle", "static", "js", "castle-app.js")
    with open(path, encoding="utf-8") as f:
        src = f.read()
    block = src[src.index("const PIP_VP_TYPES = ["):]
    block = block[:block.index("];")]
    out = []
    for label, vp, powers in re.findall(r"label: '([^']+)',\s*vp: (-?\d+),\s*powers: (_PIP_VP_MAJ|\[[^\]]*\])", block):
        allowed = list(MAJORS) if powers == "_PIP_VP_MAJ" else re.findall(r"'(\w+)'", powers)
        out.append({"label": label, "vp": int(vp), "powers": allowed})
    if len(out) < 20:
        raise RuntimeError(f"Could not read the VP catalogue from castle-app.js ({len(out)} entries)")
    return out


VP_TYPES = _load_vp_types()


def _load_war_costs() -> dict:
    """The CP cost of declaring war per pair, from the diplomacy board (castle-app.js PIP_DIPLO_COST)."""
    import os
    import re
    path = os.path.join(os.path.dirname(__file__), "..", "frontend", "castle", "static", "js", "castle-app.js")
    with open(path, encoding="utf-8") as f:
        src = f.read()
    block = src[src.index("const PIP_DIPLO_COST = {"):]
    block = block[:block.index("};")]
    return {k: v for k, v in re.findall(r"'(\w+:\w+)': '(\w+)'", block) if v != "na"}


WAR_COSTS = _load_war_costs()


# The diplomacy board's order (rows then columns): a pair's key names the
# earlier one first, as CASTLE stores it ('seljuk:byzantium', 'byzantium:hungary').
DIPLO_ORDER = MAJORS + ["crusade", "fatimids", "hungary", "poland", "venice", "kievan_rus"]


def diplo_key(k: str) -> str:
    a, _, b = str(k).partition(":")
    if a in DIPLO_ORDER and b in DIPLO_ORDER and DIPLO_ORDER.index(a) > DIPLO_ORDER.index(b):
        return f"{b}:{a}"
    return k


def stem_cost(a: int, b: int) -> int:
    """CP to shift a stem from a to b, step by step, as CASTLE's stem panel charges (_stemCost):
    leaving either end costs 3, reaching either end 1, the steps between 2."""
    total, d = 0, (1 if b > a else -1)
    while a != b:
        nxt = a + d
        total += 3 if (a, nxt) in ((0, 1), (4, 3)) else 1 if (a, nxt) in ((1, 0), (3, 4)) else 2
        a = nxt
    return total


def _schema(name: str, desc: str, props: dict | None = None, required: list | None = None) -> dict:
    return {"name": name, "description": desc,
            "input_schema": {"type": "object", "properties": props or {}, "required": required or []}}


TOOL_SCHEMAS = [
    _schema("get_state", "Current game state: turn, Turn 1 step, rulers, diplomacy matrix, minors, religion, "
            "VP, hand counts, who has passed, edict phase, active events, and the full map."),
    _schema("get_hand", "Your hand: card instance ids (use these to play), names, CP, alignment and event text."),
    _schema("get_log", "Recent public journal entries (moves, plays, dice, messages).",
            {"last_n": {"type": "integer", "description": "How many entries (default 40, max 150)."}}),
    _schema("get_discard", "Cards in the discard pile and cards removed from the game."),
    _schema("edit_board",
            "Edit the shared map (pip_markers) in one atomic save, then journal it. Operations, applied in order:\n"
            "- {op:'move', power, kind:'troops'|'ship'|'leader'|'naval_leader'|'antipope', from, to, ttype:'R'|'M'|'C' (troops), "
            "count (troops/ships; omit = whole stack), name (leaders)}\n"
            "- {op:'add', marker:{city, kind, power, ttype?, count?, name?, mil?, lead?, naval?, unit?}} (new units/leaders/status)\n"
            "- {op:'remove', city, kind, power, ttype?, count?, name?} (eliminate units / leaders)\n"
            "- {op:'set_control', city, power} (power = a major, 'grey' for independent, or a minor key)\n"
            "- {op:'add_status'|'remove_status', city, kind:'unrest'|'plunder'|'madrasa'|'cathedral'|'plague'|'fortification'|'hospital', power?}"
            " ('hospital' = The Hospital of Saint John, PIP-066: city 'crusade' only, while there is a Crusade; remove it when the Crusade ends)\n"
            "- {op:'set_leader_field', name, field:'excom'|'roland'|'mil'|'lead'|'naval'|'power', value (null removes)}"
            " ('roland' = the Song of Roland marker, PIP-090: name 'William II', value true; it rides with him; set null after his first battle or assault)\n"
            "Ships count in SQ (1 ship = 2 SQ). The tool reports skipped ops and adjacency notes. VP are recomputed automatically.",
            {"ops": {"type": "array", "items": {"type": "object"}}, "reason": {"type": "string", "description": "Short public explanation (card / CP spent)."}},
            ["ops", "reason"]),
    _schema("set_variable",
            "Change one value inside a game variable (not the map, not VP). key is one of: " + ", ".join(sorted(WRITABLE_VARS)) +
            ". path is a list of nested keys; prefer the deepest path over rewriting a whole variable. Shapes "
            "(the server refuses anything else): pip_diplomacy ['seljuk:byzantium'] = 'war'|'allied'|'none' (pair in the board's order: seljuk, byzantium, hre, "
            "normandy, papacy, crusade, then the minors; the tool fixes a reversed pair); "
            "pip_minors ['<minor>','infl','<power>'] = integer, ['<minor>','control'] = power or null, "
            "['<minor>','resolved'] = true/false (minors: fatimids, hungary, poland, venice, kievan_rus); "
            "pip_reforms ['<line>'] = steps 0-4 (lines: simony, celibacy, authority, monastic, centralization, "
            "conclaves); pip_stems ['pos','<stem>'] = 0 (fully Imperial) to 4 (fully Papal) (stems: lotharingia, "
            "franconia, bavaria, saxony, swabia; paid with CP, each step costs what the stem track shows: 3 to leave "
            "either end (0→1, 4→3), 1 to reach either end (1→0, 3→4), 2 for the steps in between; archbishops and "
            "events move it for free; the tool states the CP cost of the shift you save), ['arch','<archbishop>','papal'] = true/false (archbishops: cologne, "
            "trier, mainz, salzburg, magdeburg, hamburg, besancon, milan, aquileia, ravenna); "
            "pip_dungeons ['<captor>'] = list of captured leaders' map markers; pip_flags ['greek_fire'] = true "
            "(Greek Fire, PIP-046: the marker on the Byzantine card for the rest of the game). Read get_state first "
            "and reuse the field names it shows; never write test or probe keys.",
            {"key": {"type": "string"}, "path": {"type": "array", "items": {"type": "string"}}, "value": {},
             "reason": {"type": "string"}}, ["key", "path", "value", "reason"]),
    _schema("add_vp",
            "Record victory points exactly as CASTLE's VP picker does: only these entries exist (label → VP, who may "
            "claim it): " + "; ".join(f"'{t['label']}' {t['vp']:+d} ({'all' if len(t['powers']) == len(MAJORS) else '/'.join(t['powers'])})"
                                      for t in VP_TYPES) +
            ". Keys, fortresses and the Papacy's excommunications are counted automatically (use excommunication_vp "
            "for the latter). op 'remove' takes back one entry with that label (to fix a mistake).",
            {"power": {"type": "string", "enum": MAJORS}, "label": {"type": "string", "enum": sorted({t["label"] for t in VP_TYPES})},
             "op": {"type": "string", "enum": ["add", "remove"]}, "reason": {"type": "string"}},
            ["power", "label", "reason"]),
    _schema("excommunication_vp",
            "The Papacy's excommunication counter (1 VP each, 0-12), as on CASTLE's VP panel: +1 when an "
            "excommunication grants the Papacy its VP, -1 to undo one. The Schism is not an excommunication for this.",
            {"delta": {"type": "integer", "enum": [1, -1]}, "reason": {"type": "string"}}, ["delta", "reason"]),
    _schema("card_marker",
            "Add or remove a +1/-1 card marker on a power's board (it changes that power's next hand size). note says "
            "why (e.g. 'Guiscard excommunicated'). Ruler Falls Ill places its own marker when played as an event.",
            {"power": {"type": "string", "enum": MAJORS}, "sign": {"type": "integer", "enum": [1, -1]},
             "op": {"type": "string", "enum": ["add", "remove"]}, "note": {"type": "string"}},
            ["power", "sign", "note"]),
    _schema("play_card", "Play a card from your hand. play_type 'event' or 'ops' (CP). Another power's aligned card must be "
            "sent as 'event' (the server then gives event AND CP). pip_disposition: discarded|removed|in_play, REQUIRED for an "
            "event whose card says 'after event: sometimes' (read the text: e.g. 'remove from deck if the event happens'); "
            "pip_target optional (target power of an in-play card). After playing, apply the event / spend the CP yourself.",
            {"instance_id": {"type": "integer"}, "play_type": {"type": "string", "enum": ["event", "ops"]},
             "notes": {"type": "string"}, "pip_disposition": {"type": "string"}, "pip_target": {"type": "string"}},
            ["instance_id", "play_type", "notes"]),
    _schema("pass_turn", "Pass for the rest of this Action Phase (final for this turn). The server refuses if you must still play cards."),
    _schema("roll_dice", "Roll dice publicly (the only valid way to roll).",
            {"count": {"type": "integer"}, "sides": {"type": "integer"}, "comment": {"type": "string"}}, ["count", "comment"]),
    _schema("post_public", "Post a public message in the game journal.", {"text": {"type": "string"}}, ["text"]),
    _schema("castle_get", "GET any CASTLE endpoint of this game, path relative to /games/{id} (e.g. '/pip/edicts', "
            "'/pip/turn1/gift-options', '/active-events', '/diplomacy', '/shown-to-me' for hands revealed to you).",
            {"path": {"type": "string"}}, ["path"]),
    _schema("castle_post", "POST to any CASTLE endpoint of this game, path relative to /games/{id}. Examples: "
            "'/pip/turn1/announce' {faction,text}; '/pip/turn1/respond' {faction,item_id,accept}; '/pip/turn1/close-diplo' "
            "{faction}; '/pip/turn1/macedonian/commit' {faction,card_instance_id}; '/pip/turn1/macedonian/tiebreak' {winner}; "
            "'/pip/turn1/macedonian/gift' {card_instance_id}; '/pip/edicts/submit' {card_instance_id} with params {faction}; "
            "'/pip/edicts/cancel' {target_submission_id,restore}; '/pip/edicts/play-current' {notes,pip_disposition,pip_target}; "
            "'/pip/edicts/discard-current' {notes}; '/cards/give' {to_faction,card_instance_id,random}; "
            "'/cards/{iid}/discard-hand'; '/draw' {deck_type:'main'} (draw a card when an event says so); "
            "'/cards/random-discard' {deck_type:'main'} (discard one of YOUR cards at random; when an event makes "
            "another power discard at random, ask_player that power to do it); '/show-hand' {to_faction, "
            "show_type:'hand'} (reveal your hand privately to one power); '/show-hand-public' {notes} (reveal it to "
            "everyone); '/pip/conclave/choose' {pope_key} (simple election); '/pip/conclave/assign' {power, "
            "allocation:{candidate:n}} (reformed Conclave, after the roll); '/pip/conclave/declare' {power,count} "
            "(Simoniac discards); '/pip/pope-conclave' (a Pope dies mid-turn: opens the election); "
            "'/rulers/{faction}/rip' {successor:'<ruler key>'} (a ruler dies mid-turn, e.g. by an event: the successor "
            "takes over in CASTLE; it opens Romanos IV's unrest picks itself); moderator only: '/admin/move-card' "
            "{instance_id, target_state:'discarded'|'removed'|'in_play'|'in_hand', target_faction?} (put a card where "
            "the rules say, e.g. removed from the game) and '/active-events/{iid}/resolve' {action:'discard'|'remove'}; "
            "'/pip/romanos/pick' {faction,city}; "
            "'/pip/chivalry/submit' {faction,choice,card_instance_id}; '/unpass' with params {faction}.",
            {"path": {"type": "string"}, "body": {"type": "object"}, "params": {"type": "object"}}, ["path"]),
    _schema("ask_player", "Ask another power for a decision that is theirs to make right now (interception, avoid battle, "
            "withdrawal, response or combat card, a Turn 1 choice...). They may act with their own tools and answer.",
            {"faction": {"type": "string", "enum": MAJORS}, "question": {"type": "string"}}, ["faction", "question"]),
    _schema("write_notebook", "Replace your private notebook (your memory between turns, max ~2500 chars).",
            {"text": {"type": "string"}}, ["text"]),
    _schema("report_issue", "Record a playtest finding for the designer.",
            {"category": {"type": "string", "enum": ["castle_bug", "rules_ambiguity", "design_issue", "tool_friction"]},
             "title": {"type": "string"}, "details": {"type": "string"}}, ["category", "title", "details"]),
    _schema("done", "Finish your turn at the floor, with a short summary of what you did or decided.",
            {"summary": {"type": "string"}}, ["summary"]),
]
NEGOTIATION_TOOL = _schema("send_private", "Send a PRIVATE message to the power you are negotiating with (only they see it).",
                           {"to": {"type": "string", "enum": MAJORS}, "text": {"type": "string"}}, ["to", "text"])


_POWER_WORDS = {"seljuk": ("Seljuk",), "byzantium": ("Byzanti", "ERE"), "hre": ("HRE", "Holy Roman", "Imperial"),
                "normandy": ("Norman",), "papacy": ("Papacy", "Pope", "Papal")}


def _named_powers(text: str, me: str) -> list[str]:
    """The other major powers a card's text mentions (they carry out their own part of it)."""
    return [p for p, words in _POWER_WORDS.items() if p != me and any(w in text for w in words)]


class Seat:
    """One agent seat: its CASTLE client, private memory and tool implementations."""

    def __init__(self, seat: str, castle: Castle, board: Board):
        self.seat = seat
        self.c = castle
        self.board = board
        self.notebook = ""
        self.issues: list[dict] = []
        self.inbox: list[str] = []
        self.last_log_seq = 0
        self.ask_handler: Callable[[str, str, str], str] | None = None   # (asker, faction, question) -> answer
        self.private_handler: Callable[[str, str, str], str] | None = None   # (sender, to, text) -> status
        self.allow_private_to: set[str] = set()
        self.refusals: list[str] = []     # actions the server or a tool refused (for the error tally)

    @property
    def faction_param(self) -> str:
        return self.seat

    # ── state rendering ─────────────────────────────────────────────────────
    def state_text(self) -> str:
        g = self.c.game()
        if "error" in g:
            return f"Could not read the game: {g}"
        gv = g.get("game_variables") or {}
        out = [f"TURN {g.get('current_turn')} / {g.get('max_turns')}  status={g.get('status')}"]
        rows = []
        for p in sorted(g.get("players", []), key=lambda x: x.get("seat_order") or 0):
            if p["faction"] == "moderator":
                continue
            rows.append(f"  {p['faction']}: VP {p.get('current_vp')}, cards in hand {p.get('hand_regular', 0)} "
                        f"(+{p.get('hand_hc', 0)} home), cards next turn {p.get('cards_next_turn')}, "
                        f"passed={p.get('passed_current_turn')}")
        out.append("POWERS:\n" + "\n".join(rows))
        for k in _STATE_KEYS:
            v = gv.get(k)
            if v in (None, {}, [], ""):
                continue
            if k == "pip_diplomacy":
                v = {kk: vv for kk, vv in v.items() if vv != "none"}
            elif k == "pip_minors" and isinstance(v, dict):
                v = {m: {"infl": d.get("infl"), "control": d.get("control"), "resolved": d.get("resolved")}
                     for m, d in v.items() if isinstance(d, dict)}
            elif k == "pip_turn1" and isinstance(v, dict) and v.get("step") == "done":
                mac = v.get("macedonian") or {}
                v = {"step": "done", "civitate_outcome": v.get("outcome"), "macedonian_winner": mac.get("winner"),
                     "macedonian_totals": mac.get("totals"),
                     "diplomacy_1": {x: (v.get("diplo1") or {}).get(x) for x in ("announcer", "recipient", "items")},
                     "diplomacy_2": {x: (v.get("diplo2") or {}).get(x) for x in ("announcer", "recipient", "items")}}
            elif k == "pip_conclave" and isinstance(v, dict) and v.get("assign"):
                # Assignments are secret until everyone has assigned: show who has, not how.
                v = {**v, "assign": {p: ("yours: " + json.dumps(a) if p == self.seat else "assigned")
                                     for p, a in v["assign"].items()}}
            elif k == "pip_stems":
                v = {"note": "pos: stem loyalty 0 = fully Imperial … 4 = fully Papal; arch: papal true = the "
                             "archbishop is Papal (false = HRE)", **v}
            out.append(f"{k}: {short_json(v, 2500)}")
        if g.get("merge_conflicts"):
            out.append(f"LAST SAVE CONFLICTS: {g['merge_conflicts']}")
        markers = gv.get("pip_markers") or []
        out.append(f"KEYS HELD: {self.board.key_counts(markers)}   (computed VP: {self.board.total_vp(gv)})")
        aw = self.board.autowin(markers)
        if aw:
            out.append(f"AUTOMATIC VICTORY THRESHOLD REACHED BY: {aw}")
        ed = self.c.get(self.c.g("/pip/edicts"), log=False)
        if isinstance(ed, dict) and "error" not in ed and ed.get("status") not in (None, "skipped"):
            subs = [{k: s.get(k) for k in ("faction", "has_submitted", "card_name", "cp", "is_cancel", "cancelled", "played")}
                    for s in ed.get("submissions", [])]
            out.append(f"EDICT PHASE: status={ed.get('status')} current={ed.get('current_faction')} "
                       f"kind={ed.get('current_kind')} submissions={short_json(subs, 2000)}")
        act = self.c.get(self.c.g("/active-events"), log=False)
        if isinstance(act, list) and act:
            out.append("CARDS IN PLAY (on the table): " + "; ".join(
                f"{a['card']['card_natural_id']} {a['card']['name']} (iid {a['id']})" for a in act))
        out.append("MAP (spaces with units, markers, or control differing from base colour):\n" + self.board.render(markers))
        return "\n\n".join(out)

    def hand_text(self) -> str:
        if self.seat == "moderator":
            return "(the moderator has no hand)"
        h = self.c.get(self.c.g("/hand"), {"faction": self.seat, "include_committed": "true"}, log=False)
        if not isinstance(h, list):
            return f"Could not read hand: {h}"
        if not h:
            return "Your hand is empty."
        lines = []
        for ci in h:
            cd = ci.get("card") or {}
            align = cd.get("aligned_faction") or (cd.get("home_card_faction") if not cd.get("is_home_card") else None)
            lines.append(f"- iid {ci['id']} | {cd.get('card_natural_id')} {cd.get('name')} | CP {cd.get('ops_value')}"
                         f"{' (edict CP ' + str(cd['ops_value_headline']) + ')' if cd.get('ops_value_headline') else ''}"
                         f" | {'HOME ' + str(cd.get('home_card_faction')) if cd.get('is_home_card') else 'aligned: ' + str(align or 'neutral')}"
                         f" | state {ci.get('state')}{' (COMMITTED: not playable now)' if ci.get('state') != 'in_hand' else ''}"
                         f" | after event: {cd.get('after_event_action')}\n  {(cd.get('description') or '').strip()}")
        return "\n".join(lines)

    def log_text(self, last_n: int = 40, since_seq: int | None = None) -> str:
        log = self.c.get(self.c.g("/log"), log=False)
        if not isinstance(log, list):
            return f"Could not read log: {log}"
        if since_seq is not None:
            log = [e for e in log if (e.get("sequence_number") or 0) > since_seq]
        log = log[-last_n:]
        lines = []
        for e in log:
            d = e.get("action_data") or {}
            txt = d.get("message") or d.get("text") or ""
            brief = txt if txt else short_json({k: v for k, v in d.items() if k not in ("old_game_variables",)}, 300)
            lines.append(f"#{e.get('sequence_number')} T{e.get('turn_number')} {e.get('user_name')}: {e.get('action_type')} {brief}")
        return "\n".join(lines) or "(no new entries)"

    def max_log_seq(self) -> int:
        log = self.c.get(self.c.g("/log"), log=False)
        if isinstance(log, list) and log:
            return max(e.get("sequence_number") or 0 for e in log)
        return 0

    # ── writes ──────────────────────────────────────────────────────────────
    def push_vp(self, gv: dict) -> None:
        vp = self.board.total_vp(gv)
        self.c.patch(self.c.g("/variables"), {"vp": vp, "vp_absolute": True}, {"faction": self.faction_param}, log=False)

    def edit_board(self, ops: list, reason: str) -> str:
        g = self.c.game()
        gv = g.get("game_variables") or {}
        base = gv.get("pip_markers") or []
        new, journal, notes = apply_ops(self.board, base, ops)
        if new == base:
            return "Nothing changed.\n" + "\n".join(notes)
        r = self.c.patch(self.c.g("/variables"), {"game_variables": {"pip_markers": new}, "base": {"pip_markers": base}},
                         {"faction": self.faction_param})
        if "error" in r:
            return f"SAVE FAILED: {r}\n" + "\n".join(notes)
        conflicts = r.get("merge_conflicts")
        self.push_vp(r.get("game_variables") or {})
        self.c.message(f"[{reason}] " + " · ".join(journal), self.faction_param)
        res = "Saved. " + " · ".join(journal)
        if notes:
            res += "\nNotes:\n" + "\n".join(notes)
        if conflicts:
            res += f"\nMERGE CONFLICTS (some changes were rejected, re-read the state): {conflicts}"
        return res

    def set_variable(self, key: str, path: list, value: Any, reason: str) -> str:
        if key not in WRITABLE_VARS:
            return f"Refused: {key} is not writable here. Writable: {sorted(WRITABLE_VARS)}"
        if key == "pip_diplomacy" and len(path) == 1:
            path = [diplo_key(path[0])]
        g = self.c.game()
        gv = g.get("game_variables") or {}
        base = copy.deepcopy(gv.get(key))
        if not path:
            new = value
        else:
            new = copy.deepcopy(base) if isinstance(base, dict) else {}
            cur = new
            for p in path[:-1]:
                if not isinstance(cur.get(p), dict):
                    cur[p] = {}
                cur = cur[p]
            cur[path[-1]] = value
        body = {"game_variables": {key: new}}
        if base is not None:
            body["base"] = {key: base}
        r = self.c.patch(self.c.g("/variables"), body, {"faction": self.faction_param})
        if "error" in r:
            return f"SAVE FAILED: {r}"
        self.push_vp(r.get("game_variables") or {})
        cost = ""
        if key == "pip_stems" and len(path) == 2 and path[0] == "pos":
            was = ((base or {}).get("pos") or {}).get(path[1])
            if isinstance(was, int) and isinstance(value, int) and was != value:
                cost = f" (with CP this shift costs {stem_cost(was, value)} CP on the stem track)"
        self.c.message(f"[{reason}] {key}{'.' + '.'.join(path) if path else ''} = {short_json(value, 300)}{cost}", self.faction_param)
        extra = f"\nMERGE CONFLICTS: {r['merge_conflicts']}" if r.get("merge_conflicts") else ""
        return (f"Saved {key}{'.' + '.'.join(path) if path else ''}.{extra}"
                + (f"\nCost{cost}: if you paid with CP, check it against what your card gave." if cost else ""))

    def _write_var(self, key: str, new: Any, base: Any, journal: str) -> str:
        body = {"game_variables": {key: new}}
        if base is not None:
            body["base"] = {key: base}
        r = self.c.patch(self.c.g("/variables"), body, {"faction": self.faction_param})
        if "error" in r:
            return f"SAVE FAILED: {r}"
        self.push_vp(r.get("game_variables") or {})
        self.c.message(journal, self.faction_param)
        return "Saved." + (f"\nMERGE CONFLICTS: {r['merge_conflicts']}" if r.get("merge_conflicts") else "")

    def add_vp(self, power: str, label: str, op: str, reason: str) -> str:
        t = next((t for t in VP_TYPES if t["label"] == label and power in t["powers"]), None)
        if t is None:
            who = [t["powers"] for t in VP_TYPES if t["label"] == label]
            return f"Refused: '{label}' cannot be claimed by {power} (allowed: {who})."
        gv = self.c.game().get("game_variables") or {}
        base = copy.deepcopy(gv.get("pip_vp_store"))
        store = copy.deepcopy(base) if isinstance(base, dict) else {}
        items = list(store.get(power) or [])
        if op == "remove":
            idx = next((i for i, x in enumerate(items) if isinstance(x, dict) and x.get("label") == label), None)
            if idx is None:
                return f"Nothing to remove: {power} has no '{label}' entry."
            items.pop(idx)
            msg = f"[{reason}] {POWER_NAMES.get(power, power)} VP: removed '{label}' ({-t['vp']:+d})"
        else:
            items.append({"label": label, "vp": t["vp"]})
            msg = f"[{reason}] {POWER_NAMES.get(power, power)} VP: '{label}' ({t['vp']:+d})"
        store[power] = items
        return self._write_var("pip_vp_store", store, base, msg)

    def excommunication_vp(self, delta: int, reason: str) -> str:
        gv = self.c.game().get("game_variables") or {}
        before = int(gv.get("pip_excom") or 0)
        after = max(0, min(12, before + (1 if delta > 0 else -1)))
        if after == before:
            return f"No change: the counter is already {before}."
        return self._write_var("pip_excom", after, gv.get("pip_excom"),
                               f"[{reason}] Papacy excommunications {before} → {after}")

    def card_marker(self, power: str, sign: int, op: str, note: str) -> str:
        if op != "remove" and "ruler falls ill" in (note or "").lower():
            return ("Refused: Ruler Falls Ill places its own -1 card marker (and admin 0) when it is played as an "
                    "event; check get_state, it is already there.")
        gv = self.c.game().get("game_variables") or {}
        base = copy.deepcopy(gv.get("pip_card_markers"))
        cards = copy.deepcopy(base) if isinstance(base, dict) else {}
        raw = cards.get(power)
        items = [m for m in raw if isinstance(m, dict)] if isinstance(raw, list) else []
        sign = -1 if sign < 0 else 1
        if op == "remove":
            idx = next((i for i, m in enumerate(items) if m.get("sign") == sign and (not note or m.get("note") == note)), None)
            if idx is None:
                return f"Nothing to remove: no {sign:+d} marker{' noted ' + repr(note) if note else ''} on {power}."
            items.pop(idx)
            msg = f"{POWER_NAMES.get(power, power)}: removed a {sign:+d} card marker ({note})"
        else:
            items.append({"sign": sign, "note": note})
            msg = f"{POWER_NAMES.get(power, power)}: {sign:+d} card marker ({note})"
        cards[power] = items
        return self._write_var("pip_card_markers", cards, base, msg)

    # ── dispatcher ──────────────────────────────────────────────────────────
    def execute(self, name: str, inp: dict) -> str:
        out = self._execute(name, inp)
        if isinstance(out, str) and out.startswith(("Refused", "REFUSED", "SAVE FAILED", "ERROR")):
            self.refusals.append(f"{name}: {out[:240]}")
        elif name == "pass_turn" and '"error"' in out:
            self.refusals.append(f"pass_turn: {out[:240]}")
        return out

    def _execute(self, name: str, inp: dict) -> str:
        c = self.c
        if name == "get_state":
            return self.state_text()
        if name == "get_hand":
            return self.hand_text()
        if name == "get_log":
            return self.log_text(min(int(inp.get("last_n") or 40), 150))
        if name == "get_discard":
            d = c.get(c.g("/discard"), log=False)
            rm = c.get(c.g("/removed"), log=False)
            fmt = lambda xs: ", ".join(f"{x['card']['card_natural_id']} {x['card']['name']} (iid {x['id']})" for x in xs) if isinstance(xs, list) else str(xs)
            return f"DISCARD: {fmt(d)}\nREMOVED: {fmt(rm)}"
        if name == "edit_board":
            return self.edit_board(inp.get("ops") or [], inp.get("reason") or "")
        if name == "set_variable":
            return self.set_variable(inp.get("key", ""), inp.get("path") or [], inp.get("value"), inp.get("reason") or "")
        if name == "add_vp":
            return self.add_vp(inp.get("power", ""), inp.get("label", ""), inp.get("op") or "add", inp.get("reason") or "")
        if name == "excommunication_vp":
            return self.excommunication_vp(int(inp.get("delta") or 1), inp.get("reason") or "")
        if name == "card_marker":
            return self.card_marker(inp.get("power", ""), int(inp.get("sign") or -1), inp.get("op") or "add", inp.get("note") or "")
        if name == "play_card":
            body = {"play_type": inp.get("play_type"), "notes": inp.get("notes") or ""}
            if inp.get("play_type") == "event" and not inp.get("pip_disposition"):
                # 'sometimes' cards: the text says where the card goes after its event, and CASTLE's
                # dialog asks for it; left out, the card stays in play (Ferdinand I, Agents Game 003).
                h = c.get(c.g("/hand"), {"faction": self.seat, "include_committed": "true"}, log=False)
                ci = next((x for x in h if x.get("id") == inp.get("instance_id")), None) if isinstance(h, list) else None
                if ci and (ci.get("card") or {}).get("after_event_action") == "sometimes":
                    return ("REFUSED by the tool: where this card goes after its event depends on its text ('after "
                            "event: sometimes'). Read it and play it again with pip_disposition 'discarded', 'removed' "
                            "(e.g. 'remove from deck if the event happens') or 'in_play' (it stays on the table).")
            for k in ("pip_disposition", "pip_target"):
                if inp.get(k):
                    body[k] = inp[k]
            r = c.post(c.g(f"/cards/{inp.get('instance_id')}/play"), body, {"faction": self.seat})
            if isinstance(r, dict) and "error" not in r:
                cd = r.get("card") or {}
                done_by_server = ("\nThe server already applied Ruler Falls Ill: the target's -1 card marker and admin 0."
                                  if cd.get("card_natural_id") == "PIP-037" and inp.get("play_type") == "event" else "")
                named = _named_powers(cd.get("description") or "", self.seat) if inp.get("play_type") == "event" else []
                who = (f"\nThe text names {', '.join(POWER_NAMES[p] for p in named)}: each named power makes its own "
                       "choices and carries out its part (ask_player), and the event happens IN FULL before you spend "
                       "any CP, even what it gives to another power." if named else "")
                return (f"Played {cd.get('card_natural_id')} {cd.get('name')} as {inp.get('play_type')}; card is now "
                        f"'{r.get('state')}'. Server response: {short_json(r, 1500)}{done_by_server}{who}\nNow apply its "
                        "other effects yourself.")
            return f"REFUSED: {r}"
        if name == "pass_turn":
            return short_json(c.post(c.g("/end-turn"), None, {"faction": self.seat}))
        if name == "roll_dice":
            r = c.post(c.g("/dice"), {"sides": int(inp.get("sides") or 6), "count": int(inp.get("count") or 1),
                                      "comment": inp.get("comment") or "", "faction": self.faction_param})
            if isinstance(r, dict) and "results" in r:
                return f"Rolled {r['results']} (total {r['total']})"
            return f"ERROR: {r}"
        if name == "post_public":
            r = c.message(inp.get("text") or "", self.faction_param)
            return "posted" if "error" not in r else f"ERROR {r}"
        if name == "castle_get":
            return short_json(c.get(c.g(inp.get("path") or ""), {"faction": self.seat}), 8000)
        if name == "castle_post":
            path = inp.get("path") or ""
            admin_ok = self.seat == "moderator" and path.rstrip("/") == "/admin/move-card"   # documented above
            if not path.startswith("/") or ".." in path or (("/admin" in path) and not admin_ok):
                return ("Refused: path must be a game endpoint like '/pip/edicts/submit'"
                        + (" (of the admin endpoints only the moderator's '/admin/move-card' is open)." if "/admin" in path else "."))
            if path.rstrip("/") in ("", "/variables"):
                return "Refused: use edit_board or set_variable for game variables."
            params = dict(inp.get("params") or {})
            params.setdefault("faction", self.seat)
            return short_json(c.post(c.g(path), inp.get("body"), params), 8000)
        if name == "ask_player":
            if not self.ask_handler:
                return "You cannot ask another player from here (nested question). Decide yourself or note it."
            return self.ask_handler(self.seat, inp.get("faction", ""), inp.get("question", ""))
        if name == "write_notebook":
            self.notebook = (inp.get("text") or "")[:3000]
            return "Notebook saved."
        if name == "report_issue":
            self.issues.append({"category": inp.get("category"), "title": inp.get("title"), "details": inp.get("details")})
            return f"Recorded ({len(self.issues)} issues so far)."
        if name == "send_private":
            to = inp.get("to", "")
            if to not in self.allow_private_to or not self.private_handler:
                return f"Refused: you may only send private messages to {sorted(self.allow_private_to) or 'nobody'} right now."
            return self.private_handler(self.seat, to, inp.get("text") or "")
        return f"Unknown tool {name}"
