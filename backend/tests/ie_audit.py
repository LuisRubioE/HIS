"""IE audit bot (design section 9, item 3): whole games played through the players'
own routes, with the sequence on and its rules in "enforce", to find a state with
nobody to wait for, a menu that offers what the server refuses, an illegal play
that the server accepts, or a hand that leaks. The skeleton of phase IE-1: it plays
and passes; IE-2b places and removes influence and diplomacy, works the MPIT, makes
and breaks minor alliances and takes Austria's special actions (all in "enforce");
IE-2a makes it build (recruit, fleets, forts, EFs) from its menu and from
the map's place panel (read as the page reads it, GET /ie/place/actions, against each
part's own route); IE-5a/5c make it declare wars from the war panel (GET /ie/war/panel: the
defender, the aim, a target the panel lights up), answer the war's choices with the cards
the panel offers and carry the peace to its end; IE-5b makes it play a war's maneuver to
its end (war_only plays only that); IE-7 makes it start the Great War (gw_turns: detonated, then
that many GW turns played through the Outbreak's choices, the Maneuver Step's war actions on
IE-5b's path, the GW actions of the GW panel and the moderator's steps).

    cd backend && python -m tests.ie_audit --games 2 --turns 3 [--seed 1] [--synthetic]

Each game (the script) is a fresh SQLite database with the real card list
(tests/data_ie_catalog.json: its mandatory events, response and combat cards and
the twelve Home Cards), six players and a moderator. The pytest suite runs one
game on its own synthetic catalogue (tests/test_ie_audit.py).

Each turn: the Diplomacy (each power ends its round in turn), the Home Card kept
(11.2), then every impulse in order: the power whose impulse it is takes, at
random, one of the options its menu offers (a card for CP or for its event, a
pass for the impulse), builds (IE-2a: from the menu or a space's panel) or notes CP
spent, sometimes chains its card or puts it into Industrialization, and ends the impulse; a discarded mandatory event is resolved.
When the Action Phase is over: the National Goals (turns 1, 3, 5), each power's
Militarism, and the moderator advances the turn.

Findings:
  CRASH      an answer 5xx
  MENU       the menu offers an option the same action refuses (P1)
  ILLEGAL    a probe the rules forbid that "enforce" accepted (a card out of turn,
             a build the menu or the place panel refuses)
  READING    a probe of a reading (a rule that rests on our interpretation: sequence.problem
             reading=True) that "enforce" refused, or accepted without its warning
  STUCK      the sequence waits for nobody, or the turn does not move on
  LEAK       a card in some hand shows in the public sequence (P13), or the dice tray
             (GET /last-roll) shows anything but dice
  INVARIANT  the sequence's own state breaks a rule (a power active that passed for good...),
             or the map has more of a counter than the counter mix (E-7)
"""
import argparse
import collections
import hashlib
import json
import os
import random
import re
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
POWERS = ["germany", "uk", "france", "austria", "russia", "ottoman"]
INFLUENCE = {"influence_place", "diplomacy_place", "influence_remove", "diplomacy_remove", "mpit", "minor_alliance",
             "minor_alliance_remove", "au_grant_rights", "au_citizenship", "au_incorporate"}     # IE-2b


def play(api, gid: int, turns: int, rnd: random.Random, findings: list, seat: dict, max_steps: int = 400,
         war_rate: float = 0.1, war_only: bool = False, gw_turns: int = 0, hook=None) -> dict:
    """Play `turns` turns of game gid. api(who, method, path, **kw) -> response;
    who is "admin" (the moderator) or a seat ("p1".."p6"). Returns the stats.
    war_only: play the war in its maneuver (IE-5b) to its end, and stop there.
    gw_turns: detonate the Great War and play that many GW turns (IE-7), and stop there.
    hook(turn, power, seq): called before a power's impulse is played (the recorded cases of
    tests/make_cases.py stage a naval battle, the Italy card, a crisis there); True when it did
    something (the bot then reads the game again)."""
    stats = collections.Counter()
    # from the state's integers alone: the whole state holds a None, whose hash is an address in
    # Python 3.11 (CI's), so there the same seed played another game on every run
    base = hash(rnd.getstate()[1])
    lrnd = random.Random(base)   # the war's loose ends probe apart: the main deal unchanged
    prnd = random.Random(base + 1)   # the peace's leftovers probe apart too
    nrnd = random.Random(base + 2)   # and the Diplomacy's Ready gate (section 11) apart too

    def find(kind, msg):
        findings.append({"kind": kind, "msg": msg[:300]})

    def call(who, method, path, **kw):
        r = api(who, method, path, **kw)
        if r.status_code >= 500:
            find("CRASH", f"{method} {path} -> {r.status_code} {r.text[:200]}")
        return r

    def seq():
        return call("admin", "GET", f"/games/{gid}/ie/seq").json()

    def game():
        return call("admin", "GET", f"/games/{gid}").json()

    def menu(f):
        r = call(seat[f], "GET", f"/games/{gid}/ie/impulse/menu", params={"faction": f})
        if r.status_code >= 300:
            find("ERROR", f"{f}'s menu: {r.status_code} {r.text[:200]}")
            return {"options": []}
        return r.json()

    def act(f, kind, **args):
        r = call(seat[f], "POST", f"/games/{gid}/ie/action", params={"faction": f}, json={"kind": kind, "args": args})
        stats[f"{kind}:{'ok' if r.status_code < 300 else 'refused'}"] += 1
        return r

    def take(f, o):
        """An option the menu offered: the server must accept it (P1)."""
        r = act(f, o["kind"], **o["args"])
        if r.status_code >= 300 and r.status_code < 500:
            find("MENU", f"{f}: offered {o['kind']} {o['args']} refused: {r.text[:160]}")
        return r

    def hands():
        out = {}
        for f in POWERS:
            r = call("admin", "GET", f"/games/{gid}/hand", params={"faction": f})
            out[f] = [c for c in (r.json() if r.status_code == 200 else []) if c.get("state") == "in_hand"]
        return out

    def check(s):
        """The invariants of the public sequence."""
        if not s.get("on"):
            find("INVARIANT", "the sequence is off")
            return
        w = s.get("waiting")
        if (not w or not w.get("who")) and (s["seq"].get("gw") or {}).get("stage") != "over":      # over: nothing left to do
            find("STUCK", f"nobody to wait for in {s['seq'].get('phase')}")
        st = s["seq"]
        imp = st.get("impulse") or {}
        g = game()
        good = {p["faction"] for p in g["players"] if p["passed_current_turn"]}
        if st.get("phase") == "action" and imp.get("active") in good and not imp.get("open"):
            find("INVARIANT", f"{imp.get('active')} is active but passed for good")
        text = json.dumps(s)
        seen = {int(x) for x in re.findall(r'"instance_id": (\d+)', text)}
        for f, cs in hands().items():
            for c in cs:
                if c["id"] in seen:
                    find("LEAK", f"{f}'s card {c['id']} in the public sequence")

    def tray(who):
        # the dice tray (22 Dec 2026): dice only, never a random pick over a hand (P13)
        r = call(who, "GET", f"/games/{gid}/last-roll", params={"n": 20})
        if r.status_code >= 300:
            find("CRASH", f"the dice tray: {r.status_code} {r.text[:160]}")
            return
        for roll in r.json().get("rolls", []):
            for g in roll.get("groups", []):
                sides = g.get("sides", 6)
                if set(g) - {"why", "dice", "sides"} or not all(isinstance(v, int) and 1 <= v <= sides for v in g.get("dice", [])):
                    find("LEAK", f"the dice tray shows more than dice: {json.dumps(g)[:160]}")
        stats["tray"] += 1

    def vp_view(t):
        """IE-8: the VP view answers on every state (P11) and shows a player no other power's
        secret National Goal (P13); the moderator's "set the VP track" is accepted, or refused
        with its reason while a National Goal is secret, never a crash."""
        f = POWERS[(t + 1) % len(POWERS)]
        r = call(seat[f], "GET", f"/games/{gid}/ie/vp")
        if r.status_code != 200:
            find("INVARIANT", f"turn {t}: the VP view: {r.status_code} {r.text[:160]}")
            return
        v = r.json()
        if not v.get("on"):
            return
        text = json.dumps(v)
        for q in POWERS:
            if q == f:
                continue
            for c in call("admin", "GET", f"/games/{gid}/ie/ng/hand", params={"faction": q}).json():
                if c.get("state") == "in_hand" and c.get("secret") and f'"{c["card"]["card_natural_id"]}"' in text:
                    find("LEAK", f"turn {t}: {q}'s secret National Goal in {f}'s VP view")
        if sum(p["hidden_ng"] for p in v["powers"].values()) and v.get("can_apply"):
            find("LEAK", f"turn {t}: a player may set the VP track")
        r = call("admin", "POST", f"/games/{gid}/ie/vp/apply")
        if r.status_code >= 300 and "secret" not in r.text:
            find("INVARIANT", f"turn {t}: the moderator's VP apply: {r.status_code} {r.text[:160]}")
        stats[f"vp_apply:{'ok' if r.status_code < 300 else 'refused'}"] += 1
        stats["vp_views"] += 1

    def negotiation(d) -> None:
        """Section 11: the Diplomacy's Ready gate (games/ie/negotiation.py). While it holds, the
        table waits for the players not Ready (never the first announcer alone) and an
        announcement is refused; every player but one then says Ready (one takes it back and
        says it again), and the announcements begin."""
        n = call("admin", "GET", f"/games/{gid}/diplomacy/negotiation").json()
        if not n.get("enabled") or n.get("over"):
            return
        stats["negotiations"] += 1
        cur = d.get("current_proposer_faction")
        r = call(seat[cur], "POST", f"/games/{gid}/diplomacy/end-round")
        if r.status_code < 300:
            find("ILLEGAL", f"{cur} ended its Diplomacy round while the players negotiate")
        stats["negotiation_probes"] += 1
        left = [f for f in n["order"] if f not in n["ready"]]
        nrnd.shuffle(left)
        for k, f in enumerate(left[:max(n["needed"] - len(n["ready"]), 0)]):
            w = seq().get("waiting") or {}
            want = [x for x in n["order"] if x not in n["ready"]]
            if sorted(w.get("who") or []) != sorted(want):
                find("STUCK", f"the negotiation waits for {w.get('who')}, not for the players not Ready {want}")
            if k == 0 and nrnd.random() < 0.5:
                call(seat[f], "POST", f"/games/{gid}/diplomacy/ready", json={"faction": f, "ready": True})
                call(seat[f], "POST", f"/games/{gid}/diplomacy/ready", json={"faction": f, "ready": False})
                stats["negotiation_unready"] += 1
            r = call(seat[f], "POST", f"/games/{gid}/diplomacy/ready", json={"faction": f, "ready": True})
            if r.status_code >= 300:
                find("STUCK", f"{f} cannot say Ready: {r.text[:120]}")
                return
            n = r.json()
        if not n.get("over"):
            find("STUCK", f"every player but one is Ready and the negotiation goes on: {n}")
        w = seq().get("waiting") or {}
        if w.get("who") != [cur]:
            find("STUCK", f"the announcements began and the table waits for {w.get('who')}, not {cur}")

    def diplomacy():
        for _ in range(20):
            d = call("admin", "GET", f"/games/{gid}/diplomacy").json()
            if d.get("status") != "active":
                return
            negotiation(d)
            cur = d.get("current_proposer_faction")
            r = call(seat[cur], "POST", f"/games/{gid}/diplomacy/end-round")
            if r.status_code >= 300:
                find("STUCK", f"{cur} cannot end its Diplomacy round: {r.text[:120]}")
                return

    def probe_out_of_turn(active):
        """ILLEGAL: in "enforce" a card out of turn must be refused."""
        others = [f for f in POWERS if f != active]
        f = rnd.choice(others)
        m = menu(f)
        # a refused card (response and combat cards are played out of turn: A-12, A-13 are later phases)
        o = next((o for o in m.get("options", []) if o["kind"] == "play" and not o["ok"]), None)
        if o is None:
            return
        r = act(f, "play", **o["args"])
        if r.status_code < 300:
            find("ILLEGAL", f"{f} played a card in {active}'s impulse")
        elif r.json().get("detail") != o["why"]:
            find("MENU", f"refused with another reason: {r.json().get('detail')} / {o['why']}")
        stats["probes"] += 1

    def probe_influence(f, m):
        """ILLEGAL and MENU: an influence option the menu refuses must be refused, and
        with the same reason (in "enforce", P1)."""
        refused = [o for o in m.get("options", []) if o.get("group") in INFLUENCE and not o["ok"]]
        if not refused:
            return
        o = rnd.choice(refused)
        r = act(f, o["kind"], **o["args"])
        if r.status_code < 300:
            find("ILLEGAL", f"{f}: refused {o['kind']} {o['args']} was accepted ({o['why']})")
        elif r.json().get("detail") != o["why"]:
            find("MENU", f"{f}: {o['kind']} refused with another reason: {r.json().get('detail')} / {o['why']}")
        stats["influence_probes"] += 1

    def probe_hand_edit(t):
        """READING (5.7, free_edit.py; question 88): with "map" in ie_auto and the group "influence"
        in "enforce", a player's hand edit of an influence marker is a reading since 23 Dec 2026: it
        is accepted with its warning in the journal (never refused), and the moderator puts the board
        back at once (the moderator's edit is free)."""
        g = game()
        gv = g.get("game_variables") or {}
        if "map" not in (gv.get("ie_auto") or []) or not isinstance(gv.get("ie_markers"), list):
            return
        st = seq()["seq"]
        o = st.get("impulse") or {}
        busy = {p.get("who") for p in st.get("pending") or [] if p.get("what") == "event"}
        if o.get("open") and (o.get("card") or {}).get("use") in ("event", "mandatory"):
            busy.add(o.get("active"))
        f = prnd.choice([p for p in POWERS if p not in busy])
        base = gv["ie_markers"]
        free = [sp for sp in ("morocco", "persia", "afghanistan", "siam", "korea")
                if not any(m.get("space") == sp and m.get("type") == f"{f}_infl" for m in base)]
        if not free:
            return
        mine = base + [{"kind": "piece", "type": f"{f}_infl", "space": prnd.choice(free)}]
        r = call(seat[f], "PATCH", f"/games/{gid}/variables", params={"faction": f},
                 json={"game_variables": {"ie_markers": mine}, "base": {"ie_markers": base}})
        if "board" in (gv.get("ie_auto") or []):       # 30 Dec 2026: only the moderator edits the board (sequence.closed)
            if r.status_code != 403 or (game().get("game_variables") or {}).get("ie_markers") != base:
                find("ILLEGAL", f"turn {t}: {f}'s hand edit of the board was not refused: {r.status_code} {r.text[:160]}")
            for route, body in (("ie/chain/add", {"faction": f, "cp": 2}), ("ie/industrialization", {"faction": f, "delta": 2}),
                                ("ie/detonate-war", {}), ("ie/combat-tech", {"machine_guns": True})):
                if call(seat[f], "POST", f"/games/{gid}/{route}", params={"faction": f}, json=body).status_code != 403:
                    find("ILLEGAL", f"turn {t}: {f}'s {route} by hand was not refused")
            stats["hand_edit_probes"] += 1
            return
        if r.status_code >= 300:
            find("READING", f"turn {t}: {f}'s hand edit of an influence marker (a reading) was refused in "
                            f"enforce: {r.text[:160]}")
            return
        log = call("admin", "GET", f"/games/{gid}/log").json()
        if not any(x.get("action_type") == "ie_seq_warning" and "not by hand" in json.dumps(x.get("action_data"))
                   for x in log[-5:]):
            find("READING", f"turn {t}: {f}'s hand edit (a reading) was accepted with no warning in the journal")
        now = (game().get("game_variables") or {}).get("ie_markers")
        r = call("admin", "PATCH", f"/games/{gid}/variables", params={"faction": "moderator"},
                 json={"game_variables": {"ie_markers": base}, "base": {"ie_markers": now}})
        if r.status_code >= 300 or (game().get("game_variables") or {}).get("ie_markers") != base:
            find("INVARIANT", f"turn {t}: the moderator could not put the board back after a hand edit")
        stats["hand_edit_probes"] += 1
        stats["reading_probes"] += 1

    def third_republic(t):
        """33.3 (national.py): France made the Third Republic by the moderator's free board, then
        France's End Phase Alliance Resolution (20.9) waits for its free CP, answered as a choice."""
        g = game()
        gv = g.get("game_variables") or {}
        if "nat" not in (gv.get("ie_auto") or []) or gv.get("ie_alliance_end_turn") == t:
            return
        base = gv.get("ie_markers") or []
        mine = [dict(m, face=1) if m.get("type") == "france_government" else m for m in base]
        if not any(m.get("type") == "france_government" for m in mine):
            mine.append({"kind": "piece", "type": "france_government", "space": "pd.france.events", "face": 1})
        call("admin", "PATCH", f"/games/{gid}/variables", params={"faction": "moderator"},
             json={"game_variables": {"ie_markers": mine}, "base": {"ie_markers": base}})
        r = call("admin", "POST", f"/games/{gid}/ie/alliance-resolution", json={"reason": "end_phase"})
        if r.status_code >= 300:
            return
        if (game().get("game_variables") or {}).get("ie_tr_cp_turn") == t:     # spent in an event's resolution (once a turn)
            stats["third_republic_spent"] += 1
            return
        if not (r.json().get("hold") or {}).get("power") == "france":
            find("INVARIANT", f"turn {t}: the Third Republic's free CP were not offered: {r.text[:160]}")
            return
        stats["third_republic"] += 1

    BUILDS = ("recruit", "fleet", "fort", "ef")
    _pieces = {}

    def counter_mix():
        """INVARIANT (E-7): no counter on the map more times than the mix has it."""
        if not _pieces:
            from app.castle import ie_tracks
            _pieces.update(ie_tracks.board()["pieces"])
        ms = (game().get("game_variables") or {}).get("ie_markers") or []
        n = collections.Counter(m.get("type") for m in ms if isinstance(m, dict))
        for t, k in n.items():
            if t in _pieces and k > int(_pieces[t].get("count") or 1):
                find("INVARIANT", f"{k} {t} on the map, {_pieces[t].get('count') or 1} in the counter mix")

    def panel(f, place, part):
        """The map's place panel as the page asks for it now, in one request (GET
        /ie/place/actions): its part must be that part's own route's answer (P1)."""
        q = {"faction": f, "place": place}
        both = call(seat[f], "GET", f"/games/{gid}/ie/place/actions", params=q).json()
        route = {"build": "place-options", "move": "move/place"}[part]
        own = call(seat[f], "GET", f"/games/{gid}/ie/{route}", params=q).json()
        stats["panel_reads"] += 1
        if both.get("on") and both.get(part) != own:
            find("MENU", f"{f}: the place panel's {part} at {place} is not /ie/{route}'s own answer")
        return own

    def place_options(f, place):
        return panel(f, place, "build")

    def build(f, m):
        """IE-2a: a build from the menu, or from a space's panel (the map), the same verdict."""
        if rnd.random() < 0.5:
            opts = [o for o in m["options"] if o["kind"] in BUILDS]
        else:
            spaces = sorted({o["args"].get("space") for o in m["options"] if o["kind"] in BUILDS and o["args"].get("space")})
            if not spaces:
                return False
            opts = place_options(f, rnd.choice(spaces)).get("options", [])
        good = [o for o in opts if o["ok"] and o["cp"] <= m["impulse"]["left"]]
        bad = [o for o in opts if not o["ok"]]
        # ILLEGAL: what is refused stays refused, for the same reason (the first one always, then at random)
        if bad and (rnd.random() < 0.3 or not stats["build_probes"]):
            o = rnd.choice(bad)
            r = act(f, o["kind"], **o["args"])
            if r.status_code < 300:
                find("ILLEGAL", f"{f}: a refused build was accepted: {o['kind']} {o['args']} ({o['why']})")
            elif r.json().get("detail") != o["why"]:
                find("MENU", f"{f}: build refused with another reason: {r.json().get('detail')} / {o['why']}")
            stats["build_probes"] += 1
        if not good:
            return False
        take(f, rnd.choice(good))
        stats["builds"] += 1
        return True

    def gw_view(f, who=None):
        return call(who or seat[f], "GET", f"/games/{gid}/ie/gw/panel", params={"faction": f}).json()

    def war_view(f, who=None):
        return call(who or seat[f], "GET", f"/games/{gid}/ie/war/panel", params={"faction": f}).json()

    def war_answer(c) -> bool:
        """IE-5: a war's choice, answered with one of the whole answers the war panel offers
        (its cards are the chooser's own hand, P13); a card that is not in the hand first,
        refused."""
        f = c["who"] if c["who"] in POWERS else POWERS[0]
        who = seat[f] if c["who"] in POWERS else "admin"
        v = war_view(f, who)
        mine = next((x for x in v.get("choices") or [] if x["id"] == c["id"]), None)
        if mine is None:
            find("STUCK", f"{f} must answer {c['kind']} and the war panel does not show it")
            return False
        if c.get("card"):
            bad = call(who, "POST", f"/games/{gid}/ie/action", params={"faction": f},
                       json={"kind": "end_choice", "args": {"id": c["id"], "picks": [c["options"][0]["id"]],
                                                            "card": 999999}})
            if bad.status_code < 300:
                find("ILLEGAL", f"{f}: {c['kind']} answered with a card not in the hand")
            stats["war_probes"] += 1
        if c["kind"] == "war_free" and c["who"] in POWERS and lrnd.random() < 0.7 and free_move(f):
            return True
        ok = [a for a in mine["answers"] if a["ok"]]
        if not ok:
            find("STUCK", f"{f}: no answer to {c['kind']} is accepted: {[a['why'] for a in mine['answers']][:2]}")
            return False
        a = rnd.choice(ok)
        r = call(who, "POST", f"/games/{gid}/ie/action", params={"faction": f},
                 json={"kind": a["kind"], "args": a["args"]})
        stats[f"war_choice:{c['kind']}"] += 1
        if r.status_code >= 300:
            find("MENU", f"{f}: the war panel's answer {a['args']} to {c['kind']} refused: {r.text[:160]}")
            return False
        return True

    def free_move(f) -> bool:
        """17.0: a free redeployment or naval movement after the war, from the map, at no CP; another
        power's is refused."""
        other = next(p for p in POWERS if p != f)
        counter_mix()
        ms = (game().get("game_variables") or {}).get("ie_markers") or []

        def at(p):
            return sorted({x.get("space") for x in ms if (_pieces.get(x.get("type")) or {}).get("power") == p
                           and (_pieces.get(x.get("type")) or {}).get("group") in ("army", "ef", "naval")
                           and not str(x.get("space") or "").startswith("pd.")})
        for p in (other, f):
            place = lrnd.choice(at(p) or [None])
            if place is None:
                continue
            info = panel(p, place, "move")
            if not info.get("modes"):
                continue
            kind = lrnd.choice(info["modes"])
            picks = [u["type"] for u in info["units"] for _ in range(u["n"]) if (u["group"] == "naval") == (kind == "naval_move")]
            ts = call(seat[p], "GET", f"/games/{gid}/ie/move/targets",
                      params={"faction": p, "kind": kind, "from": place, "picks": json.dumps(picks)}).json().get("targets") or []
            good = [t for t in ts if t["ok"]]
            if p == other:
                if [t for t in good if not t["cost"]]:
                    find("ILLEGAL", f"{p}: a free move is lit in {f}'s free moves (17.0)")
                stats["free_probes"] += 1
                continue
            if any(t["cost"] for t in good):
                find("INVARIANT", f"{f}: a free move after the war costs CP (17.0)")
            if not good:
                return False
            t = lrnd.choice(good)
            r = act(f, kind, **{"from": place, "to": t["to"], "picks": picks})
            if r.status_code >= 300:
                find("MENU", f"{f}: a lit free {kind} {place}->{t['to']} was refused: {r.text[:160]}")
                return False
            stats[f"free:{kind}"] += 1
            return True
        return False

    def war_declare(f) -> bool:
        """IE-5a: a war declared from the panel: a defender it accepts, an aim, a lit target;
        a target it refuses probed first (P1)."""
        v = war_view(f)
        d = v.get("declare")
        if not d:
            return False
        ds = [o for o in d["defenders"] if o["ok"]]
        if not ds:
            return False
        dfn = rnd.choice(ds)["args"]["defender"]
        aim = rnd.choice(["conquest", "liberation", "unification"])
        t = call(seat[f], "GET", f"/games/{gid}/ie/war/declare-targets",
                 params={"faction": f, "defender": dfn, "aim": aim}).json()
        if not t.get("aim", {}).get("ok"):
            return False
        bad = [o for o in t["targets"] if not o["ok"]]
        if bad and rnd.random() < 0.5:
            o = rnd.choice(bad)
            r = act(f, "war_declare", **o["args"])
            if r.status_code < 300:
                find("ILLEGAL", f"{f}: a refused war on {dfn} ({o['args']}) was accepted: {o['why']}")
            stats["war_probes"] += 1
        good = [o for o in t["targets"] if o["ok"]]
        if not good:
            return False
        take(f, rnd.choice(good))
        stats["wars"] += 1
        return True

    def war_on(w) -> None:
        """IE-5a/5c: a war under way, out of its maneuver (IE-5b's, war_step), with no choice
        open. One run by the server: the moderator carries it on; one declared in the ledger
        alone is played by hand, its declarer says it is over."""
        if w.get("stage") is None:
            take(w["attacker"], {"kind": "war_over", "args": {}})
            return
        o = war_view(POWERS[0], "admin").get("step")
        if not o or not o["ok"]:
            find("STUCK", f"the war waits ({w.get('stage')}) and the moderator cannot carry it on: {o}")
            return
        stats["war_steps"] += 1
        r = call("admin", "POST", f"/games/{gid}/ie/action", params={"faction": POWERS[0]},
                 json={"kind": o["kind"], "args": o["args"]})
        if r.status_code >= 300:
            find("MENU", f"the war panel's {o['kind']} {o['args']} refused: {r.text[:160]}")

    def respond(s) -> bool:
        """The response cards (responses.py): whoever is asked plays one of the cards offered, or not; nobody
        else is told whom the game waits for, nor what for."""
        if not (menu(POWERS[0]).get("responses") or {}).get("awaited"):
            return False
        ms = {f: menu(f) for f in POWERS}
        asked = [f for f in POWERS if ms[f]["responses"].get("ask")]
        if not asked:
            find("STUCK", f"a response is awaited and nobody is asked: {(s.get('waiting') or {})}")
            return False
        for f in POWERS:
            if f not in asked:
                w = call(seat[f], "GET", f"/games/{gid}/ie/seq").json().get("waiting") or {}
                if w.get("who") or "window" in ms[f]["responses"]:
                    find("LEAK", f"{f} learns that {w.get('who')} is asked: {w}")
        f = rnd.choice(asked)
        a = ms[f]["responses"]["ask"]
        stats[f"asked:{a['what']}"] += 1
        plays = [(c, o) for c in a["cards"] for o in c["options"]]
        if plays and rnd.random() < 0.7:
            c, o = rnd.choice(plays)
            r = act(f, "respond", window=a["id"], card=c["iid"], option=o["id"])
            stats[f"response:{c['nid']}"] += 1
            if r.status_code >= 300:
                find("MENU", f"{f}: {c['name']} ({o['id']}) offered at {a['what']} refused: {r.text[:160]}")
                act(f, "respond", window=a["id"])
            return True
        r = act(f, "respond", window=a["id"], **({"quiet": "turn"} if a["quiet"] and rnd.random() < 0.2 else {}))
        if r.status_code >= 300:
            find("STUCK", f"{f} cannot say no at {a['what']}: {r.text[:160]}")
            return False
        return True

    def answer_choices(st) -> bool:
        """IE-6: the choices open (End Phase, stability): each answered as its menu offers it,
        or with other picks the server must accept; wrong picks first, refused (P1). The
        moderator's own are answered by the moderator, naming any power."""
        ch = [p for p in (st or {}).get("pending") or [] if p.get("what") == "choice"]
        if not ch:
            return False
        c = ch[0]
        if str(c.get("kind") or "").startswith("war_"):
            return war_answer(c)
        f = c["who"] if c["who"] in POWERS else POWERS[0]
        who = seat[f] if c["who"] in POWERS else "admin"
        o = None
        if str(c.get("kind") or "").startswith("gw_") and c["who"] in POWERS:       # IE-7: the GW panel offers it
            v = gw_view(f)
            o = next((x for x in v.get("choices", []) if x["id"] == c["id"]), None)
            if o is None or not o["answer"]["ok"]:
                find("STUCK", f"{f} must answer {c['kind']} and the GW panel does not offer it")
                return False
            others = [x["id"] for p in POWERS if p != f for x in gw_view(p).get("choices", [])]
            if c["id"] in others:
                find("LEAK", f"{f}'s GW choice {c['kind']} in another power's GW panel")
        elif c["who"] in POWERS:
            m = menu(f)
            o = next((o for o in m["options"] if o["kind"] == "end_choice" and o["args"]["id"] == c["id"]), None) \
                if "options" in m else c               # the Great War: the choice is the sequence's own (ie-endphase.js)
            if o is None:
                find("STUCK", f"{f} must answer {c['kind']} and its menu does not offer it")
                return False
        bad = call(who, "POST", f"/games/{gid}/ie/action", params={"faction": f},
                   json={"kind": "end_choice", "args": {"id": c["id"], "picks": ["nowhere"] * int(c["pick"])}})
        if bad.status_code < 300:
            find("ILLEGAL", f"{f}: a wrong answer to {c['kind']} was accepted")
        ids = [x["id"] for x in c["options"]]
        picks = rnd.sample(ids, int(c["pick"])) if rnd.random() < 0.5 else list(c["default"])
        args = {"id": c["id"], "picks": picks}
        if c.get("card") and picks == ["card"]:                # an event asks for a card of the hand: the menu lists them
            cards = (menu(f).get("event_cards") or {}).get(c["id"]) or []
            if cards:
                args["card"] = rnd.choice(cards)["id"]
            elif "no" in ids:                               # asked whatever the hand holds (nobody is told it is empty)
                args["picks"] = picks = ["no"]
            else:
                find("STUCK", f"{f} must give a card ({c['msg'][:80]}) and none is offered")
                return False
        r = call(who, "POST", f"/games/{gid}/ie/action", params={"faction": f}, json={"kind": "end_choice", "args": args})
        stats[f"choice:{c['kind']}"] += 1
        if c["kind"] == "gw_card" and picks == ["play"] and "keep it" in r.text:     # offered whatever the card is (P13)
            args["picks"] = picks = ["keep"]
            r = call(who, "POST", f"/games/{gid}/ie/action", params={"faction": f}, json={"kind": "end_choice", "args": args})
        if r.status_code >= 300:
            find("MENU", f"{f}: the answer {picks} to {c['kind']} refused: {r.text[:160]}")
            return False
        return True

    def move(f, m):
        """IE-4: a move from a place's panel to a destination the server lights up (each
        target's verdict is the POST's, P1), a probe of one it refuses, or a pacification."""
        left = m["impulse"]["left"]
        pac = [o for o in m["options"] if o["kind"] == "pacify" and o["ok"] and o.get("cp", 1) <= left]
        if pac and rnd.random() < 0.8:
            take(f, rnd.choice(pac))
            stats["pacify"] += 1
            return True
        counter_mix()                                   # loads the counter mix
        ms = (game().get("game_variables") or {}).get("ie_markers") or []
        places = sorted({x.get("space") for x in ms if isinstance(x, dict)
                         and (_pieces.get(x.get("type")) or {}).get("power") == f
                         and (_pieces.get(x.get("type")) or {}).get("group") in ("army", "ec", "ef", "naval")})
        if not places:
            return False
        place = rnd.choice(places)
        info = panel(f, place, "move")
        if info.get("pacify") and info["pacify"]["ok"] and info["pacify"]["cp"] <= left and rnd.random() < 0.3:
            take(f, info["pacify"])
            stats["pacify"] += 1
            return True
        if not info.get("modes"):
            return False
        kind = rnd.choice(info["modes"])
        units = [u for u in info["units"] if (u["group"] == "naval") == (kind == "naval_move")]
        picks = [u["type"] for u in units for _ in range(u["n"])]
        if kind == "naval_move":
            land = [u["type"] for u in info["units"] if u["group"] in ("army", "ec", "ef")]
            if land and rnd.random() < 0.5:
                picks.append(rnd.choice(land))
        res = call(seat[f], "GET", f"/games/{gid}/ie/move/targets",
                   params={"faction": f, "kind": kind, "from": place, "picks": json.dumps(picks)}).json()
        ts = res.get("targets") or []
        bad = [t for t in ts if not t["ok"]]
        # ILLEGAL: what the map refuses stays refused, for the same reason (the first one always, then at random)
        if bad and (rnd.random() < 0.4 or not stats["move_probes"]):
            t = rnd.choice(bad)
            r = act(f, kind, **{"from": place, "to": t["to"], "picks": picks})
            if r.status_code < 300:
                find("ILLEGAL", f"{f}: a refused {kind} {place}->{t['to']} was accepted ({t['why']})")
            elif r.json().get("detail") != t["why"]:
                find("MENU", f"{f}: {kind} refused with another reason: {r.json().get('detail')} / {t['why']}")
            stats["move_probes"] += 1
        good = [t for t in ts if t["ok"] and (t["cost"] or 0) <= left]
        if not good:
            return False
        t = rnd.choice(good)
        r = act(f, kind, **{"from": place, "to": t["to"], "picks": picks})
        if r.status_code >= 300 and r.status_code < 500:
            find("MENU", f"{f}: a lit {kind} {place}->{t['to']} was refused: {r.text[:160]}")
        else:
            stats[f"move:{kind}"] += 1
        return True

    def loose_probes(war, actor, t, imp, gv) -> None:
        """The war's loose ends (war_loose), in "enforce": a free naval battle with no war naval
        move behind it is refused; a negotiated peace's terms out of bounds are refused; the war
        budget counters sit on the budgets (where "war" is in ie_auto)."""
        ms = gv.get("ie_markers") or []
        due = {x[1] for x in (imp.get("moved") or []) if imp.get("power") == t and imp.get("kind") == "war_naval"}
        opening = {b["box"] for b in (call(seat[actor], "GET", f"/games/{gid}/ie/war",
                                           params={"faction": actor}).json().get("war") or {}).get("opening") or []}
        # where another power's ships stand, "no naval move behind it" is a reading: it only warns
        met = {x.get("space") for x in ms if (_pieces.get(x.get("type")) or {}).get("group") == "naval"
               and (_pieces.get(x.get("type")) or {}).get("power") != actor}
        ships = sorted({x.get("space") for x in ms if (_pieces.get(x.get("type")) or {}).get("power") == actor
                        and (_pieces.get(x.get("type")) or {}).get("group") == "naval"
                        and not str(x.get("space") or "").startswith("pd.")} - due - opening - met - {None})
        if ships and t == actor:
            sp = lrnd.choice(ships)
            r = call(seat[actor], "POST", f"/games/{gid}/ie/naval-battle", params={"faction": actor},
                     json={"space": sp, "against": []})
            if r.status_code < 300:
                find("ILLEGAL", f"{actor}: a free naval battle in {sp} with no war naval move was accepted")
            stats["war_probes"] += 1
            stats["loose_probes"] += 1
        pa, pd = war.get("attacker"), war.get("defender")
        if actor in (pa, pd):
            r = act(actor, "war_end", how="negotiated", winner="attacker", options=3)
            if r.status_code < 300:
                find("ILLEGAL", f"{actor}: a negotiated peace with 3 treaty options was accepted")
            stats["war_probes"] += 1
            stats["loose_probes"] += 1
        if "war" in (game().get("game_variables") or {}).get("ie_auto", []):
            for p, n in (war.get("budget") or {}).items():
                wb = [x.get("space") for x in ms if x.get("type") == f"{p}_wb"]
                if p in POWERS and n and wb and not all(str(w).endswith(f".{n}") for w in wb):
                    find("INVARIANT", f"{p}'s war budget is {n}, its counter on {wb}")

    def gw_takers(war) -> list:
        from app.castle.games.ie import gw_order as ORDER
        t = war.get("turn_of")
        return ORDER.takers(war, t) if ORDER.is_bonus(t) else []
    nbmode = {}

    def war_step(st) -> bool:
        """IE-5b: one step of a war in its maneuver, from the war's own menu and the map's
        panel (each target's verdict is the POST's, P1), with probes of what they refuse.
        A land battle is fought to its end with the defaults; a naval battle the war starts
        is called off by its attacker (the naval battles have their own tests)."""
        war = st["war"]
        gv = game().get("game_variables") or {}
        if gv.get("ie_battle"):
            b = call("admin", "GET", f"/games/{gid}/ie/land-battle").json().get("battle") or {}
            ans = (b["attacker"] if b.get("step") == "att" else (b.get("def_player") or b.get("main_defender"))
                   if b.get("step") == "def" else (b.get("answering") or b.get("attacker")))
            bw = (seq().get("waiting") or {}).get("who") or []
            if ans in POWERS and ans not in bw:          # section 11: the battle's answer, not the war impulse
                find("STUCK", f"the land battle waits for {ans} ({b.get('step')}) and the table for {bw}")
            stats["battle_waits"] += 1
            if b.get("step") in ("att", "def"):
                who = b["attacker"] if b["step"] == "att" else (b.get("def_player") or b.get("main_defender"))
                r = call("admin", "POST", f"/games/{gid}/ie/land-battle/declare", json={"support": {}, "extra": 0},
                         params={"faction": who})
            else:
                # the advance (18.7.1): at least one unit of the main force, when several may
                keys = [u["key"] for u in (b.get("choices") or {}).get("units") or []][:1]
                r = call("admin", "POST", f"/games/{gid}/ie/land-battle/answer",
                         json={"keys": keys} if b.get("step") == "advance" and keys else
                         {"fort": True} if (b.get("choices") or {}).get("fort") and lrnd.random() < 0.5 else {},
                         params={"faction": b.get("answering") or b.get("attacker")})
            if r.status_code >= 300:
                find("STUCK", f"the war's land battle: {r.text[:160]}")
                return False
            stats["war_battle_steps"] += 1
            if (b.get("choices") or {}).get("fort"):
                stats["fort_cancel_offered"] += 1
            return True
        if gv.get("ie_naval"):
            nb = gv["ie_naval"]
            if nbmode.setdefault((nb.get("space"), nb.get("attacker"), war.get("impulse_no")), lrnd.random() < 0.5):
                r = call("admin", "POST", f"/games/{gid}/ie/naval-battle/answer", json={})      # fought with the defaults
                if r.status_code >= 300:
                    find("STUCK", f"the war's naval battle at {nb.get('step')}: {r.text[:160]}")
                    return False
                stats["war_naval_steps"] += 1
                return True
            r = call(seat.get(nb.get("attacker")) or "admin", "POST", f"/games/{gid}/ie/naval-battle/cancel",
                     params={"faction": nb.get("attacker")})
            if r.status_code >= 300:
                r = call("admin", "POST", f"/games/{gid}/ie/naval-battle/cancel")
            if r.status_code >= 300:
                find("STUCK", f"the war's naval battle: {r.text[:160]}")
                return False
            stats["war_naval_battles"] += 1
            return True
        t = war.get("turn_of")
        takers = gw_takers(war)                      # 25.7.1: a bonus impulse, for any player of the alliance
        if takers:
            t = rnd.choice(takers)
            stats["gw_bonus_impulses"] += 1
        j = (war.get("impulse") or {}).get("joint")
        if j:                                            # 15.2.2: each of the allies moves in it, then says so
            t = next((p for p in j["powers"] if p not in j["done"]), t)
            stats["war:joint"] += 1
        sides = war.get("sides") or {}
        actor = t if t in POWERS else war.get("attacker") or next(
            (ps[0] for ps in (sides.get("attacker") or [], sides.get("defender") or []) if t in ps and ps), None)
        s_wait = seq().get("waiting") or {}
        if t and actor not in (s_wait.get("who") or []) and t in POWERS:
            find("STUCK", f"the war waits for {s_wait.get('who')} but it is {t}'s war impulse")
        if t is None:
            m = call(seat[war["attacker"]], "GET", f"/games/{gid}/ie/war", params={"faction": war["attacker"]}).json()
            o = next((o for o in m.get("options", []) if o["kind"] == "war_end" and o["ok"]), None)
            if o is None:
                find("STUCK", "every power in the war passed and nobody may end it")
                return False
            take(war["attacker"], o)
            return True
        extra = {} if t in POWERS else {"for": t}
        # ILLEGAL: another power's war action out of turn, in "enforce"
        other = next((p for p in (war.get("initiative") or []) if p in POWERS and p != actor and p not in takers), None)
        # with three or more powers the war's initiative is a reading (IE-R23, question 57): out of
        # turn only warns there, so it is not probed
        many = war.get("kind") != "gw" and len(war.get("initiative") or []) > 2
        if other and rnd.random() < 0.2 and not many and not j:
            r = act(other, "war_jno")
            if r.status_code < 300:
                find("ILLEGAL", f"{other}: a war action out of turn was accepted")
            stats["war_probes"] += 1
        m = call(seat[actor], "GET", f"/games/{gid}/ie/war", params={"faction": actor}).json()
        opts = [o for o in m.get("options", []) if o["ok"]]
        imp = war.get("impulse") or {}
        mine = imp.get("power") == t or bool(j)
        if war.get("uk_free"):
            stats["war:uk_free"] += 1
        enforce = (seq().get("rules") or {}).get("war") == "enforce"
        if enforce and lrnd.random() < 0.35:
            loose_probes(war, actor, t, imp, gv)
        if mine and (rnd.random() < 0.4 or imp.get("extra")):
            o = next((o for o in opts if o["kind"] == "war_done" and (not j or o["args"].get("for", actor) == t)), None)
            if o:
                take(actor, o)
                stats["war_done"] += 1
                return True
        counter_mix()
        ms = gv.get("ie_markers") or []
        places = sorted({x.get("space") for x in ms if isinstance(x, dict)
                         and (_pieces.get(x.get("type")) or {}).get("power") == t
                         and (_pieces.get(x.get("type")) or {}).get("group") in ("army", "ec", "ef", "naval")
                         and not str(x.get("space") or "").startswith("pd.")})
        if imp.get("extra"):
            places = [imp["extra"]["space"]]
        if war.get("kind") == "gw" and lrnd.random() < 0.6:       # the Great War is fought: the attacks from everywhere
            from app.castle.games.ie import gw_trench as TRENCH
            tb = TRENCH.marked(gv)
            for place in sorted(places, key=lambda x: (x not in tb, lrnd.random())):
                info = call(seat[actor], "GET", f"/games/{gid}/ie/war/place",
                            params={"faction": actor, "place": place, **({"for": t} if extra else {})}).json()
                bats = [b for b in info.get("battles", []) if b["ok"]] if info.get("on") else []
                if place in tb and [b for b in info.get("battles", []) if b["to"] != place and b["to"] in tb]:
                    find("MENU", f"{actor}: a battle from {place} on another trench battle space is offered (28.1.2)")
                if not bats:
                    continue
                b = lrnd.choice(bats)
                r = act(actor, "war_battle", **{"from": place, "to": b["to"]}, **extra)
                if 300 <= r.status_code < 500:
                    find("MENU", f"{actor}: a lit war battle {place}->{b['to']} was refused: {r.text[:160]}")
                else:
                    stats["war:battle" + (":inside" if b["to"] == place and place in tb else "")] += 1
                return True
        for place in rnd.sample(places, min(3, len(places))):
            info = call(seat[actor], "GET", f"/games/{gid}/ie/war/place",
                        params={"faction": actor, "place": place, **({"for": t} if extra else {})}).json()
            if not info.get("on"):
                continue
            bats = [b for b in info.get("battles", []) if b["ok"]]
            if bats and rnd.random() < 0.4:
                b = rnd.choice(bats)
                free = not extra and not b.get("amphibious") and b["to"] != place and lrnd.random() < 0.5
                if free:
                    # the loose ends (war_loose): the panel's free Land battle button is the war's battle action
                    before = (war.get("budget") or {}).get(t)
                    r = call(seat[actor], "POST", f"/games/{gid}/ie/land-battle", params={"faction": actor},
                             json={"att": place, "dfn": b["to"]})
                    after = ((seq()["seq"].get("war") or {}).get("budget") or {}).get(t)
                    if r.status_code < 300 and b.get("cost") and after != (before or 0) - b["cost"]:
                        find("INVARIANT", f"{actor}: a free land battle {place}->{b['to']} spent {before}->{after}")
                else:
                    r = act(actor, "war_battle", **{"from": place, "to": b["to"]}, **extra)
                if r.status_code >= 300 and r.status_code < 500:
                    find("MENU", f"{actor}: a lit war battle {place}->{b['to']} was refused: {r.text[:160]}")
                else:
                    stats["war:battle" + (":free" if free else "")] += 1
                return True
            res = [x for x in info.get("reserves", []) if x["ok"]]
            if res and rnd.random() < 0.3:
                r = act(actor, "war_deploy", to=place, picks=res[0]["picks"], **extra)
                if r.status_code >= 300 and r.status_code < 500:
                    find("MENU", f"{actor}: a lit deployment to {place} was refused: {r.text[:160]}")
                else:
                    stats["war:deploy"] += 1
                return True
            if not info.get("modes"):
                continue
            kind = rnd.choice(info["modes"])
            if j and "war_naval" not in info["modes"]:
                continue
            if mine and imp.get("kind") in ("war_rail", "war_naval") and imp["kind"] in info["modes"]:
                kind = imp["kind"]
            units = [u for u in info["units"] if (u["group"] == "naval") == (kind == "war_naval")]
            picks = [u["type"] for u in units for _ in range(u["n"])]
            if kind == "war_naval":
                land = [u["type"] for u in info["units"] if u["group"] in ("army", "ec", "ef")]
                if land and rnd.random() < 0.3:
                    picks.append(rnd.choice(land))
            q = {"faction": actor, "kind": kind, "from": place, "picks": json.dumps(picks), **({"for": t} if extra else {})}
            ts = call(seat[actor], "GET", f"/games/{gid}/ie/war/targets", params=q).json().get("targets") or []
            bad = [x for x in ts if not x["ok"]]
            if bad and rnd.random() < 0.4:              # ILLEGAL: what the map refuses stays refused, for the same reason
                x = rnd.choice(bad)
                r = act(actor, kind, **{"from": place, "to": x["to"], "picks": picks}, **extra)
                if r.status_code < 300:
                    find("ILLEGAL", f"{actor}: a refused {kind} {place}->{x['to']} was accepted ({x['why']})")
                    return True
                if r.json().get("detail") != x["why"]:
                    find("MENU", f"{actor}: {kind} refused with another reason: {r.json().get('detail')} / {x['why']}")
                stats["war_probes"] += 1
            good = [x for x in ts if x["ok"]]
            if not good:
                continue
            x = rnd.choice(good)
            r = act(actor, kind, **{"from": place, "to": x["to"], "picks": picks}, **extra)
            if r.status_code >= 300 and r.status_code < 500:
                find("MENU", f"{actor}: a lit {kind} {place}->{x['to']} was refused: {r.text[:160]}")
            else:
                stats[f"war:{kind}"] += 1
            return True
        for k in ("war_done", "war_pass", "war_jno"):
            o = next((o for o in opts if o["kind"] == k), None)
            if o:
                take(actor, dict(o, args=dict(o["args"], **extra)))
                stats[f"war:{k}"] += 1
                return True
        find("STUCK", f"{t}'s war impulse: nothing it may do ({[o.get('why') for o in m.get('options', [])][:3]})")
        return False

    def gw_hands_private(t):
        """P13: no GW panel shows another power's GW card."""
        mine = {}
        for f in POWERS:
            v = gw_view(f)
            mine[f] = {c["nid"] for c in (v.get("mine") or {}).get("gw_cards", [])}
            text = json.dumps({k: x for k, x in v.items() if k != "mine"})
            for x in re.findall(r'"instance_id": (\d+)', text):
                find("LEAK", f"GW turn {t}: a card instance in {f}'s GW panel ({x})")
        stats["gw_views"] += 1
        return mine

    def gw_card(t) -> bool:
        """27.1: a card of the Great War's deck, at random, in its holder's impulse: its event or its bonus action."""
        cs = [c for c in hands()[t] if c.get("deck_type") == "gw"]
        k = war_key()
        must = any(c["card"]["card_natural_id"] == "IE-310" for c in cs)
        if not cs or k in tried or (not must and rnd.random() < 0.6):
            return False
        tried.add(k)
        c = next((c for c in cs if c["card"]["card_natural_id"] == "IE-310"), None) or rnd.choice(cs)
        how = "event" if must else rnd.choice(["ops", "event", "event"])
        r = call(seat[t], "POST", f"/games/{gid}/cards/{c['id']}/play", params={"faction": t}, json={"play_type": how})
        stats[f"gw_card:{c['card']['card_natural_id']}:{how}:{'ok' if r.status_code < 300 else 'refused'}"] += 1
        return r.status_code < 300

    tried = set()

    def war_key():
        w = seq()["seq"].get("war") or {}
        return (w.get("war_turn"), w.get("impulse_no"))

    def gw_play():
        """IE-7: the Great War detonated, then gw_turns GW turns played. The alliances first: the
        moderator moves their markers by hand (the map's save), as a table would."""
        gv = game().get("game_variables") or {}
        ms = [dict(m) for m in gv.get("ie_markers") or []]
        box = {"germany": "ta_committed", "austria": "ta_aligned", "uk": "te_committed", "france": "te_committed",
               "russia": "te_aligned"}
        for m in ms:
            p = str(m.get("type") or "")[:-len("_alliance")] if str(m.get("type") or "").endswith("_alliance") else None
            if p in box:
                m["space"] = f"alliance.{box[p]}"
        r = call("admin", "PATCH", f"/games/{gid}/variables", params={"faction": "moderator"},
                 json={"game_variables": dict(gv, ie_markers=ms)})
        if r.status_code >= 300:
            find("CRASH", f"the alliances by hand: {r.status_code} {r.text[:160]}")
        r = call("admin", "POST", f"/games/{gid}/ie/detonate-war", params={"faction": "moderator"})
        if r.status_code >= 300:
            find("STUCK", f"the Great War does not detonate: {r.text[:160]}")
            return
        gw_run(gw_turns)

    def gw_run(upto):
        """The Great War under way, up to the Maneuver Step of that GW turn (or its end)."""
        last = None
        for _ in range(max_steps):
            s = seq()
            check(s)
            st = s["seq"]
            gw = st.get("gw") or {}
            if not gw:
                find("STUCK", "the Great War has no sequence of its own")
                return
            if gw.get("stage") == "over" or game()["status"] != "active":
                stats["gw_over"] += 1
                return
            if gw.get("war_turn", 0) >= upto and gw.get("stage") == "maneuver":
                stats["gw_turns"] = gw["war_turn"]
                return
            gv = game().get("game_variables") or {}
            key = (gw.get("war_turn"), gw.get("stage"))
            if key != last:
                last = key
                stats[f"gw_stage:{gw.get('stage')}"] += 1
                gw_hands_private(gw.get("war_turn"))
            if respond(s) or answer_choices(st):
                continue
            war = st.get("war") or {}
            if gw.get("stage") == "maneuver" and war.get("stage") == "maneuver" and war.get("turn_of"):
                t = rnd.choice(gw_takers(war) or [war["turn_of"]])
                if t in POWERS and not gv.get("ie_battle") and gw_card(t):
                    continue
                if t in POWERS and rnd.random() < 0.15 and not (war.get("impulse") or {}).get("power"):
                    os_ = [o for o in gw_view(t).get("options", []) if o["kind"] in ("gw_action", "gw_declare")]
                    if not any(o["kind"] == "gw_action" for o in os_):
                        find("MENU", f"{t}'s GW impulse: the GW panel offers no GW action")
                    os_ = [o for o in os_ if o["ok"] and (o["kind"] == "gw_action" or rnd.random() < 0.15)]
                    if os_:                          # which one: 27.5, or a neutral power attacked (32.4)
                        o = rnd.choice(os_)
                        take(t, o)
                        stats[f"gw_act:{(o.get('args') or {}).get('what') or 'declare'}"] += 1
                        continue
                if not war_step(st):
                    return
                continue
            v = gw_view(POWERS[0], who="admin")
            o = next((o for o in v.get("options", []) if o["kind"] == "gw_step"), None)
            if o is None or not o["ok"]:
                find("STUCK", f"GW turn {gw.get('war_turn')}, {gw.get('stage')}: the moderator cannot carry it on "
                              f"({(o or {}).get('why')}; war {json.dumps(war)[:200]})")
                return
            r = call("admin", "POST", f"/games/{gid}/ie/action", params={"faction": POWERS[0]},
                     json={"kind": "gw_step", "args": {}})
            stats["gw_steps"] += 1
            if r.status_code >= 300:
                find("MENU", f"the GW panel's gw_step refused: {r.text[:160]}")
                return
        find("STUCK", f"the Great War did not reach GW turn {upto} in {max_steps} steps")

    def new_admin(f) -> bool:
        """IE-022: the National Goals drawn again, at once (the event waits for it)."""
        me = next((p for p in game()["players"] if p["faction"] == f), {})
        if not (me.get("extra_state") or {}).get("pending_new_admin"):
            return False
        stats["new_admin"] += 1
        r = call(seat[f], "POST", f"/games/{gid}/ie/ng/draw", params={"faction": f, "new_admin": "true"})
        if r.status_code < 300:
            drawn = [c["id"] for c in r.json()]
            held = [c["id"] for c in call(seat[f], "GET", f"/games/{gid}/ie/ng/hand", params={"faction": f}).json()
                    if c.get("state") == "in_hand"]
            body = {"keep_instance_id": drawn[0]}
            if len(held) + 1 >= 4:                       # "if you have 4 NG cards return one"
                body["return_from_hand_instance_id"] = held[0]
            r = call(seat[f], "POST", f"/games/{gid}/ie/ng/select", params={"faction": f}, json=body)
        if r.status_code >= 300:
            find("STUCK", f"{f}'s New Administration redraw: {r.text[:160]}")
            return False
        return True

    if gw_turns:
        gw_play()
        return dict(stats)

    if war_only:
        for _ in range(max_steps):
            s = seq()
            check(s)
            war = s["seq"].get("war") or {}
            if war.get("stage") != "maneuver":
                stats["war_stage"] = war.get("stage")
                break
            if respond(s) or answer_choices(s["seq"]):
                continue
            if not war_step(s["seq"]):
                break
        else:
            find("STUCK", f"the war did not end in {max_steps} steps")
        return dict(stats)

    start = game()["current_turn"]
    for _turn in range(turns):
        t = game()["current_turn"]
        diplomacy()
        for step in range(max_steps):
            s = seq()
            check(s)
            st = s["seq"]
            if (game().get("game_variables") or {}).get("great_war"):      # a Crisis detonated it (23.0): played to its end
                stats["gw_by_crisis"] += 1
                gw_run(99)
                stats["to"], stats["from"] = game()["current_turn"], start
                return dict(stats)
            if st.get("phase") != "action":
                break
            w = s["waiting"]
            if respond(s) or answer_choices(st):
                continue
            tie = s.get("tie")
            if tie:                                    # 8.6: a tied power's player (Italy's: the moderator) chooses
                if (tie["power"] if tie["power"] in POWERS else "moderator") not in (s["waiting"].get("who") or []):
                    find("STUCK", f"{tie['power']} is tied and the table waits for {s['waiting']}")
                r = call(seat.get(tie["power"], "admin"), "POST", f"/games/{gid}/ie/alliance-choice",
                         json={"kind": rnd.choice(tie["ask"])}, params={"faction": tie["power"]} if tie["power"] in POWERS else {})
                stats["alliance_ties"] += 1
                if r.status_code >= 300:
                    find("STUCK", f"{tie['power']}'s tie: {r.text[:160]}")
                    break
                continue
            if (s.get("event") or {}).get("nid") == "IE-022" and new_admin(s["event"]["who"]):
                continue
            if st.get("pending"):
                p = st["pending"][0]
                take(p["who"], {"kind": "event_resolved", "args": {"card": p.get("card")}})
                continue
            if (st.get("war") or {}).get("stage") == "maneuver":      # IE-5b: the war's maneuver
                if not war_step(st):
                    break
                continue
            if st.get("war"):           # IE-5a/5c: carried on by the moderator; one in the ledger only, by hand
                war_on(st["war"])
                continue
            if s.get("home_pending"):
                for f in s["home_pending"]:
                    o = next((o for o in menu(f)["options"] if o["kind"] == "home_card" and o["ok"]), None)
                    if o:
                        take(f, o)
                    else:
                        find("STUCK", f"{f} must choose a Home Card and is offered none")
                continue
            f = (st.get("impulse") or {}).get("active")
            if not f:
                find("STUCK", f"no active power in the Action Phase: {json.dumps(st.get('impulse'))[:200]}")
                break
            if hook is not None and hook(t, f, st):
                stats["hooks"] += 1
                continue
            if rnd.random() < 0.15:
                probe_out_of_turn(f)
            if step == 2:
                probe_hand_edit(t)
            m = menu(f)
            ok = [o for o in m["options"] if o["ok"]]
            if m.get("impulse"):           # an impulse under way: spend, maybe chain or industrialize, end
                left = m["impulse"]["left"]
                extra = [o for o in ok if o["kind"] in ("chain", "industrialize", "use_chain")]
                if extra and rnd.random() < 0.25:
                    take(f, rnd.choice(extra))
                    continue
                # IE-2b: an influence action the menu offers (its CP are within the impulse's)
                infl = [o for o in ok if o.get("group") in INFLUENCE and o.get("cp", 0) <= left]
                if infl and rnd.random() < 0.5:
                    k = rnd.choice(sorted({o["kind"] for o in infl}))      # a kind, then one of its targets
                    o = rnd.choice([o for o in infl if o["kind"] == k])
                    stats[f"influence:{o['kind']}"] += 1
                    take(f, o)
                    continue
                if rnd.random() < 0.15:
                    probe_influence(f, m)
                east = [o for o in ok if o["kind"] == "ng_eastern" and o.get("cp", 0) <= left]
                if east and prnd.random() < 0.5:                  # IE-238's Special (national.py)
                    take(f, prnd.choice(east))
                    stats["ng_eastern"] += 1
                    continue
                if rnd.random() < war_rate and war_declare(f):
                    continue
                if left > 0 and rnd.random() < 0.4 and move(f, m):
                    continue
                if left > 0 and rnd.random() < 0.6 and build(f, m):
                    continue
                spends = [o for o in ok if o["kind"] == "spend" and 0 < o["args"]["cp"] <= left]
                if spends and rnd.random() < 0.6:
                    take(f, rnd.choice(spends))
                    continue
                o = next((o for o in ok if o["kind"] == "end_impulse"), None)
                if o is None:
                    why = next((o.get("why") for o in m["options"] if o["kind"] == "end_impulse"), None)
                    find("STUCK", f"{f}'s impulse ({m['impulse']}) is open and it cannot end it: {why}")
                    break
                take(f, o)
                continue
            plays = [o for o in ok if o["kind"] == "play"]
            passes = [o for o in ok if o["kind"] == "pass" and not o["args"]["for_good"]]
            if passes and (not plays or rnd.random() < 0.3):
                take(f, passes[0])
            elif plays:
                take(f, rnd.choice(plays))
            else:
                bad = [o for o in m["options"] if o["kind"] in ("play", "pass")]
                find("STUCK", f"{f} can neither play nor pass: {[o.get('why') for o in bad][:3]}")
                break
        else:
            find("STUCK", f"turn {t}: the Action Phase did not end in {max_steps} steps")
        if game()["status"] != "active":
            break
        if t in (1, 3, 5):
            for f in POWERS:
                # The turn's own draw first: a New Administration redraw still pending no longer
                # takes it (IE-022, fixed 22 Dec 2026); then the redraw, if one is waiting.
                r = call(seat[f], "POST", f"/games/{gid}/ie/ng/draw", params={"faction": f})
                if r.status_code >= 300 and "already chosen" in r.text:
                    r = None
                elif r.status_code < 300 and isinstance(r.json(), list) and r.json():
                    body = {"keep_instance_id": r.json()[0]["id"]}
                    r = call(seat[f], "POST", f"/games/{gid}/ie/ng/select", params={"faction": f}, json=body)
                    if r.status_code >= 300 and "return one from your hand" in r.text:      # 20.11
                        r = call(seat[f], "POST", f"/games/{gid}/ie/ng/select", params={"faction": f},
                                 json=dict(body, return_from_hand_instance_id=body["keep_instance_id"]))
                if r is not None and r.status_code >= 300:
                    find("STUCK", f"turn {t}: {f}'s National Goals: {r.text[:160]}")
                    continue
                new_admin(f)
        counter_mix()
        if _turn == turns - 1:                 # the last turn: what it changes leaves the deal before it alone
            third_republic(t)
        for f in POWERS:
            call(seat[f], "POST", f"/games/{gid}/ie/militarism", params={"faction": f}, json={"kind": "army"})
        check(seq())
        # IE-6: the End Phase ran with the last Militarism; what it asks is answered before the advance
        for _ in range(60):
            s = seq()
            if not (respond(s) or answer_choices(s["seq"])):
                break
            check(seq())
        tray(seat[POWERS[t % len(POWERS)]])
        # IE-3: the read-only LoC view answers on every state the game reaches (P11), and
        # what it would displace at peace is among the broken LoCs it lists
        r = call(seat[POWERS[t % 6]], "GET", f"/games/{gid}/ie/loc", params={"power": POWERS[t % 6]})
        if r.status_code != 200:
            find("INVARIANT", f"turn {t}: the LoC view: {r.status_code} {r.text[:160]}")
        elif r.json().get("on"):
            v = r.json()
            if {d["space"] for d in v["displace"]} - {b["space"] for b in v["broken"]}:
                find("INVARIANT", f"turn {t}: {v['power']} displaces stacks whose LoC is not broken")
            stats["loc_views"] += 1
        vp_view(t)
        r = call("admin", "POST", f"/games/{gid}/advance-turn")
        if r.status_code >= 300:
            find("STUCK", f"turn {t}: the moderator cannot advance: {r.text[:160]}")
            break
        stats["turns"] += 1
    stats["from"], stats["to"] = start, game()["current_turn"]
    return dict(stats)


class TimeUp(Exception):
    """--seconds are over."""


def new_game(api, users, seat, enforce: bool = True, name: str = "ie audit") -> int:
    players = [{"faction": f, "user_id": users[seat[f]]["id"]} for f in POWERS] + \
              [{"faction": "moderator", "user_id": users["admin"]["id"]}]
    r = api("admin", "POST", "/games", json={"game_type_code": "ie", "name": name, "players": players})
    r.raise_for_status()
    gid = r.json()["id"]
    if enforce:
        api("admin", "POST", f"/games/{gid}/ie/seq/switch",
            json={"rules": {"order": "enforce", "cp": "enforce", "influence": "enforce", "build": "enforce",
                             "move": "enforce", "war": "enforce", "gw": "enforce"}}).raise_for_status()
    return gid


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="ie_audit")
    ap.add_argument("--games", type=int, default=1)
    ap.add_argument("--turns", type=int, default=3)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--gw", type=int, default=0, help="the Great War from the start, this many GW turns")
    ap.add_argument("--seconds", type=int, default=0, help="stop there and report what was played")
    ap.add_argument("--war-rate", type=float, default=0.1)
    ap.add_argument("--synthetic", action="store_true", help="the small test catalogue instead of the real card list")
    a = ap.parse_args(argv)
    url = f"sqlite:///{tempfile.mkdtemp(prefix='castle-ie-audit-')}/audit.db"
    os.environ["DATABASE_URL"] = url
    os.environ.setdefault("SECRET_KEY", "castle-audit-secret")
    os.environ.setdefault("ENVIRONMENT", "test")
    sys.path.insert(0, os.path.dirname(HERE))
    from app.database import Base, SessionLocal, engine
    import app.main as _main
    from fastapi.testclient import TestClient
    from app.castle import models as cm
    from app.castle import rng as _rng
    from tests.seeding import seed_catalog, seed_users
    Base.metadata.create_all(bind=engine)
    _n = {"i": 0}

    def _seed():
        _n["i"] += 1
        return hashlib.sha256(f"ie_audit/{a.seed}/{_n['i']}".encode()).digest()
    _rng.new_seed = _seed
    db = SessionLocal()
    try:
        if a.synthetic:
            seed_catalog(db)
        else:
            cat = json.load(open(os.path.join(HERE, "data_ie_catalog.json"), encoding="utf-8"))["cards"]
            for c in cat:
                db.add(cm.CastleCard(game_type_code="ie", card_natural_id=c["card_natural_id"], name=c["name"],
                                     card_type=c["card_type"], deck_type=c["deck_type"], ops_value=c["ops_value"],
                                     is_home_card=c["card_type"] == "home", home_card_faction=c.get("home_card_faction"),
                                     available_from_turn=c["available_from_turn"],
                                     after_event_action=c["after_event_action"], mandatory_event=bool(c["mandatory"])))
            db.commit()
        users = seed_users(db)
    finally:
        db.close()
    findings: list = []
    seat = {f: f"p{i + 1}" for i, f in enumerate(POWERS)}
    with TestClient(_main.app, raise_server_exceptions=False) as client:
        started, played = time.monotonic(), collections.Counter()

        def api(who, method, path, **kw):
            if a.seconds and time.monotonic() - started > a.seconds:
                raise TimeUp
            if method == "POST":
                played[(kw.get("json") or {}).get("kind") or re.sub(r"\d+", "N", path.split("/", 3)[-1])] += 1
            return client.request(method, f"/api/castle{path}",
                                  headers={"Authorization": f"Bearer {users[who]['token']}"}, **kw)
        for k in range(a.games):
            rnd = random.Random(a.seed * 1000 + k)
            gid = new_game(api, users, seat, name=f"ie audit {a.seed} {k + 1}")
            try:
                stats = play(api, gid, a.turns, rnd, findings, seat, war_rate=a.war_rate, gw_turns=a.gw)
            except TimeUp:
                print(f"game {k + 1}: stopped by the clock; sent: {dict(played)}", flush=True)
                break
            print(f"game {k + 1}: turns {stats.get('from')} -> {stats.get('to')}; {stats}", flush=True)
    by = collections.Counter(f["kind"] for f in findings)
    print(f"findings: {dict(by) or 'none'}")
    for f in findings[:40]:
        print(f"  {f['kind']}: {f['msg']}")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
