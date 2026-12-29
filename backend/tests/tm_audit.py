"""TM audit: whole games played through the players' own routes, to find what a
player can no longer do now that the map is closed to hand edits (step 3) and
the rules are enforced (G3).

    cd backend && python -m tests.tm_audit --games 3 --turns 3 --out /tmp/tm_audit.md

Each game is a fresh SQLite database with the real card list
(tests/data_tm_catalog.json), four players and a moderator. The players play
the Diplomacy, the Headlines, the Spring, every impulse of the Action Phase
(cards for CP or event, the action menu, land moves, the windows and battles
they are asked about, the card events' choices) and the Winter, choosing at
random among what the server offers. The moderator acts only when nothing a
player may do moves the game on, and each time is reported.

Findings:
  CRASH      an answer 5xx from the server
  MENU       the action menu offers a choice the same action then refuses
  STUCK      a step no player could answer (the moderator closed or skipped it)
  MODERATOR  a step of the normal flow only the moderator may take
  ILLEGAL    a probe the rules forbid (out of turn, another power's units, a Nao
             before Turn 3, over the CP, a hand edit of the game's state...)
             that the server accepted
  INVARIANT  the game's state breaks something that must always hold
  REFUSED    the refusals the players met, counted (to read, not all are faults)

The players follow a basic strategy (14 Dec 2026): the higher card for CP, the
actions that score (control, unrest, recruits) before the others, moves toward
spaces worth VP held by an enemy they are at war with, sieges begun and
assaulted. After every turn the VP of each player and where they come from
(castle/tm_vp.py) go to the report.

A smarter player (16 Dec 2026): each player asks to be paused in every card
window while holding a card that fits, and plays it there (Combat cards, Ambush,
Witchcraft, Leadership, Pursuit...); intercepts, avoids battle and charges at
times; declares wars in the War Segment (on a power whose spaces border its own,
paid with its cheapest cards); plays a card as its event when it is a Home card,
a low-CP event or a card the server automates, and keeps Combat and Response
cards for the windows; marches its larger stacks, with their leaders, along the
shortest road toward the nearest key, strategic or fortified space of a power it
is at war with; builds and sails Naos to explore and found settlements.

After every impulse and every turn the state is checked against what must hold
(INVARIANT): no counter class beyond its force pool, a leader in one place only,
no units of two powers at war together in a space without a siege or a battle
under way, no units of two powers at peace together, the private settings of one
player never shown to another.

The random player is simple: a STUCK may be the script's own limit (it did not
find the answer a person would). Each finding names the route, the step and the
server's words, to check by hand.
"""
import argparse
import collections
import copy
import hashlib
import json
import os
import random
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
FACTIONS = ["muslim", "portugal", "spain", "france"]


def run_game(seed: int, turns: int, impulses: int, findings: list, refused: collections.Counter, log,
             extra: dict = None, menu_rate: float = 0.15) -> dict:
    url = f"sqlite:///{tempfile.mkdtemp(prefix='castle-tm-audit-')}/audit.db"
    os.environ["DATABASE_URL"] = url
    os.environ.setdefault("SECRET_KEY", "castle-audit-secret")
    os.environ.setdefault("ENVIRONMENT", "test")
    sys.path.insert(0, os.path.dirname(HERE))
    from app.database import Base, SessionLocal, engine
    import app.main as _main
    from fastapi.testclient import TestClient
    from app.castle import models as cm
    from app.castle import rng as _rng
    from tests.seeding import seed_users

    Base.metadata.create_all(bind=engine)
    rnd = random.Random(seed)
    _n = {"i": 0}

    def _seed():
        _n["i"] += 1
        return hashlib.sha256(f"tm_audit/{seed}/{_n['i']}".encode()).digest()
    _rng.new_seed = _seed

    db = SessionLocal()
    try:
        cat = json.load(open(os.path.join(HERE, "data_tm_catalog.json"), encoding="utf-8"))["cards"]
        for c in cat:
            db.add(cm.CastleCard(game_type_code="tm", card_natural_id=c["card_natural_id"], name=c["name"],
                                 card_type=c["card_type"], deck_type="main", ops_value=c["ops_value"],
                                 ops_value_headline=c.get("ops_value_headline"),
                                 is_home_card=c["card_type"] == "home", home_card_faction=c.get("home_card_faction"),
                                 available_from_turn=c["available_from_turn"],
                                 after_event_action=c["after_event_action"],
                                 mandatory_event=c["card_type"] == "mandatory"))
        for k in range(14):        # resources (not in the card list): to pay ransoms, as benefits
            db.add(cm.CastleCard(game_type_code="tm", card_natural_id=f"TM-{600 + k}", name=f"naval resource {k}",
                                 card_type="resource", deck_type="naval", ops_value=1 + k % 3))
        for k in range(8):
            db.add(cm.CastleCard(game_type_code="tm", card_natural_id=f"TM-{650 + k}", name=f"caravan resource {k}",
                                 card_type="resource", deck_type="caravan", ops_value=1 + k % 2))
        db.commit()
        users = seed_users(db)
    finally:
        db.close()

    stats = collections.Counter()
    extra = extra if extra is not None else {}
    extra.setdefault("vp", [])
    extra.setdefault("probes", {})
    with TestClient(_main.app, raise_server_exceptions=bool(os.environ.get("AUDIT_RAISE"))) as client:     # a 5xx is a finding, not the end
        def api(who, method, path, **kw):
            h = {"Authorization": f"Bearer {users[who]['token']}"}
            return client.request(method, f"/api/castle{path}", headers=h, **kw)

        seat = {f: f"p{i + 1}" for i, f in enumerate(FACTIONS)}
        players = [{"faction": f, "user_id": users[seat[f]]["id"]} for f in FACTIONS] + \
                  [{"faction": "moderator", "user_id": users["admin"]["id"]}]
        r = api("admin", "POST", "/games", json={"game_type_code": "tm", "name": f"audit {seed}", "players": players})
        r.raise_for_status()
        gid = r.json()["id"]
        where = {"turn": 1, "phase": "setup"}

        def raw_gv():
            """The game's variables as the server holds them (not scrubbed for a player)."""
            s = SessionLocal()
            try:
                g = s.get(cm.CastleGame, gid)
                return copy.deepcopy(g.game_variables or {}), (g.current_turn or 1)
            finally:
                s.close()

        def nids(f):
            """The natural ids of the main-deck cards in f's hand."""
            return {c.get("card", {}).get("card_natural_id"): c for c in hand(f)}

        def finding(kind, what, detail=""):
            key = (kind, what, str(detail)[:1200])
            findings.append({"kind": kind, "what": what, "detail": str(detail)[:1200], "seed": seed,
                             "turn": where["turn"], "phase": where["phase"], "key": key})

        def act(f, method, path, **kw):
            """A request by a player (f a faction) or by the moderator (f == 'moderator')."""
            p = kw.pop("params", {}) or {}
            p.setdefault("faction", f)
            who = "admin" if f == "moderator" else seat[f]
            res = api(who, method, path, params=p, **kw)
            route = re.sub(r"/\d+", "/{id}", path.split(f"/games/{gid}", 1)[-1]) or "/"
            if res.status_code >= 500:
                rg, _t = raw_gv()
                finding("CRASH", f"{method} {route}", res.text[:200] + " | body: " + json.dumps(kw.get("json"), default=str)[:300]
                        + " | engagement: " + json.dumps(rg.get("tm_engagement"), default=str)[:800]
                        + " | last: " + json.dumps(last_logs(4), default=str)[:600])
            elif res.status_code >= 400:
                try:
                    why = str(res.json().get("detail"))
                except Exception:          # noqa: BLE001
                    why = res.text
                refused[(f"{method} {route}", re.sub(r"\d+", "N", why)[:140])] += 1
            else:
                stats["accepted"] += 1
            return res

        def moderator(path, what, method="POST", **kw):
            finding("MODERATOR", what, path)
            return act("moderator", method, path, **kw)

        def game():
            return api("admin", "GET", f"/games/{gid}").json()

        def gv():
            return game().get("game_variables") or {}

        def hand(f):
            res = api(seat[f], "GET", f"/games/{gid}/hand", params={"faction": f})
            return [c for c in (res.json() if res.status_code == 200 else []) if c.get("state") == "in_hand"]

        # each player's pauses (the r100b round, 17 Dec 2026): per group of windows held, ask or
        # never, at times with a condition (only in my spaces); what the server then asks is
        # checked against it (WINDOW findings)
        from app.castle.games.tm import windows as _W
        win_profile = {}
        for _f in FACTIONS:
            sett, conds = {}, {}
            for g_ in _W.groups_for(_f):
                sett[g_] = rnd.choices(("held", "ask", "never"), weights=(0.5, 0.25, 0.25))[0]
                if rnd.random() < 0.15:
                    conds[g_] = [{"mine": True}]
            win_profile[_f] = (sett, conds)
            r_ = act(_f, "POST", f"/games/{gid}/tm/window-config", json={"settings": sett, "conditions": conds})
            if r_.status_code < 300:
                got = r_.json().get("settings") or {}
                bad = {g_: (m_, got.get(g_)) for g_, m_ in sett.items() if got.get(g_) != m_}
                if bad:
                    finding("WINDOW", "the pause settings saved are not the ones sent", f"{_f}: {bad}")
        window_seen = set()

        def window_check(st, raw):
            """The players a card window waits for, against their settings (no conditions)."""
            step = st.get("step")
            if step not in _W.WINDOWS or (st.get("id"), step) in window_seen:
                return
            window_seen.add((st.get("id"), step))
            group = _W.WINDOWS[step][0]
            if group in _W.ALWAYS:
                return
            eligible = (raw.get("pending") or {}).get("eligible") or []
            waiting = raw.get("waiting") or []
            stats["windows_checked"] += 1
            for p in eligible:
                if p not in seat:
                    continue
                sett, conds = win_profile[p]
                if conds.get(group) or group not in sett:
                    continue
                mode = sett[group]
                held = [c for c in _W.fits(step, p) if c in nids(p)]
                asked = p in waiting
                why = None
                if mode == "never" and asked:
                    why = "asked although set to never"
                elif mode == "ask" and not asked:
                    why = "not asked although set to ask"
                elif mode == "held" and held and not asked:
                    why = f"not asked although set to held and holding {held}"
                elif mode == "held" and not held and asked:
                    why = "asked although set to held and holding no card that fits"
                if why:
                    finding("WINDOW", f"{step} ({group}): {why}", f"{p}; waiting {waiting}, eligible {eligible}")

        # ── what must always hold ───────────────────────────────────────────
        seen_inv = set()
        rels = {}

        def invariant(what, detail):
            k = (what, "")                 # once per game and kind of breach
            if k in seen_inv:              # once per game: a state that stays wrong is one finding
                return
            seen_inv.add(k)
            if os.environ.get("AUDIT_DUMP"):              # the state and the journal, to replay a breach
                with open(os.path.join(os.environ["AUDIT_DUMP"], f"inv-{seed}-{len(seen_inv)}.json"), "w") as fh:
                    json.dump({"what": what, "gv": raw_gv()[0], "log": last_logs(60)}, fh, default=str)
            detail = f"{detail} | last: " + json.dumps(last_logs(6), default=str)[:900]    # what just happened
            finding("INVARIANT", what, detail)

        if os.environ.get("AUDIT_TRACE"):                 # where a counter type first goes beyond the pool
            import traceback
            from app.castle import deck_engine as _de
            from app.castle.games.tm import spring as _SP
            _orig_save, _over_seen = _de._tm_save_gv, set()

            def _traced_save(db_, game_, gv_):
                _orig_save(db_, game_, gv_)
                over = _SP.overdrawn([m for m in (game_.game_variables or {}).get("tm_markers") or [] if isinstance(m, dict)])
                for ct in sorted(over - _over_seen):
                    stack = [ln.strip() for ln in traceback.format_stack()[:-1] if "/app/" in ln][-8:]
                    finding("TRACE", f"{ct} beyond the pool", " <- ".join(reversed(stack)))
                _over_seen.clear()
                _over_seen.update(over)
            _de._tm_save_gv = _traced_save

        def check_invariants(label):
            from app.castle.deck_engine import _tm_board_def
            from app.castle.games.tm import engagement as E
            from app.castle.games.tm import spring as SP
            from app.castle.games.tm.diplomacy import player_of
            g, turn = raw_gv()
            d = _tm_board_def()
            ms = g.get("tm_markers") or []
            # 1. no counter type beyond its force pool
            n_ct = collections.Counter(m.get("ctype") for m in ms if m.get("kind") == "unit")
            for ct, n in n_ct.items():
                cap = int((d["catalog"].get(ct) or {}).get("count") or 0)
                if cap and n > cap:
                    if os.environ.get("AUDIT_DUMP"):          # the markers, to replay a breach
                        with open(os.path.join(os.environ["AUDIT_DUMP"], f"pool-{seed}-{ct}.json"), "w") as fh:
                            json.dump(ms, fh)
                    invariant(f"more {ct} counters on the board than the force pool has", f"{label}: {n} of {cap}")
            # 2. a leader in one place only
            for lid, n in collections.Counter(m.get("id") for m in ms if m.get("kind") == "leader").items():
                if n > 1:
                    invariant(f"leader {lid} in {n} places", label + ": " + ", ".join(
                        str(m.get("space")) for m in ms if m.get("kind") == "leader" and m.get("id") == lid))
            # 3. units of two powers at war together only in a siege or a battle under way;
            #    of two powers at peace, never (13.1)
            eng = g.get("tm_engagement") or {}
            busy = {eng.get("to"), eng.get("from")} if eng.get("step") not in (None, "done") else set()
            sieges = g.get("tm_sieges") or {}
            at = collections.defaultdict(set)
            for m in ms:
                if m.get("kind") != "unit" or m.get("lent_to"):
                    continue
                sid = m.get("space")
                if sid not in d["spaces"]:
                    continue
                cls = SP._cls(m)
                pl = player_of(cls.split("|")[0]) if cls else None
                pw = cls.split("|")[0] if cls else None
                if pl and pw:
                    at[(sid, cls.split("|")[1] == "ns" or "corsair" in cls)].add((pl, pw))
            # land and naval apart: ships in a port may share it with enemy land units that
            # entered by land (the moderator's ruling of 16 Dec 2026); taking control of the
            # port sends the ships out (12.2), so ships in an enemy-held port are a fault
            bd = E.board(g, turn)
            for (sid, naval), who in at.items():
                c = bd.controller(sid)
                waiting = {x.get("space") for x in (g.get("tm_port_retreats") or [])}   # the owner still to choose
                if naval and c and sid not in sieges and sid not in busy and sid not in waiting:
                    for p_, _pw in who:
                        if player_of(c) and player_of(c) != p_ and E.at_war(g, _pw, c):
                            invariant("naval units in a port their enemy holds (12.2)", f"{label}: {sid} {p_}/{c}")
            for (sid, _naval), who in at.items():
                pls = sorted({p for p, _ in who})
                if len(pls) < 2 or sid in busy:
                    continue
                for i, a in enumerate(pls):
                    for b in pls[i + 1:]:
                        # by power, not by player: "muslim" is on no Diplomacy Chart (the Muslim player's
                        # North Africa allied to Spain read as neither, the audit of 17 Dec 2026)
                        pa = sorted({w for p_, w in who if p_ == a})
                        pb = sorted({w for p_, w in who if p_ == b})
                        pairs = [(x, y) for x in pa for y in pb]
                        if any(E.at_war(g, x, y) for x, y in pairs):
                            if sid not in sieges:
                                invariant("units of two players at war together, with no siege", f"{label}: {sid} {a}/{b} "
                                          + str(sorted(who)))
                        elif not all(E.friendly(g, x, y) or (sid == "gibraltar" and {x, y} == {"castile", "nasrid"})
                                     for x, y in pairs):           # 20.1: the two share Gibraltar in the truce
                            invariant("units of two players not at war (nor allied) together", f"{label}: {sid} {a}/{b} "
                                      + str(sorted(who)))
            # 5. 9.2 and 18.4: a loan only to an ally (or another power of the same player);
            #    an alliance that turns into war is reported with its loans (NOTE)
            from app.castle.games.tm import diplomacy as DIP
            for i, a in enumerate(DIP.MAJORS):
                for b in DIP.MAJORS[i + 1:]:
                    now = DIP.relation(g, a, b)
                    was = rels.get((a, b))
                    rels[(a, b)] = now
                    if was == "allied" and now == "war":
                        lent = [(m.get("ctype"), m.get("space"), m.get("lent_to")) for m in ms if m.get("lent_to")
                                and {(d["catalog"].get(m.get("ctype")) or {}).get("power"), m.get("lent_to")} & {a, b}]
                        finding("NOTE", "an alliance turned into war in the same turn", f"{label}: {a}/{b}; lent squadrons: {lent}"
                                + " | last: " + json.dumps(last_logs(8), default=str)[:900])
                        stats["alliance_to_war"] += 1
            for m in ms:
                if not m.get("lent_to"):
                    continue
                owner = (d["catalog"].get(m.get("ctype")) or {}).get("power")
                r_ = m["lent_to"]
                own_p, rec_p = player_of(owner or ""), player_of(r_)
                if label.startswith("end of turn"):
                    invariant("a squadron still on loan after the Winter (18.4)", f"{label}: {m.get('ctype')} lent to {r_} in {m.get('space')}")
                elif own_p != rec_p and E.at_war(g, owner, r_) and ("lentwar", owner, r_) not in seen_inv:
                    seen_inv.add(("lentwar", owner, r_))         # an ally turned enemy (Muslim join, events): for the ruling
                    finding("NOTE", "a squadron lent to a power its owner is now at war with",
                            f"{label}: {owner} -> {r_} in {m.get('space')} | last: " + json.dumps(last_logs(10), default=str)[:900])
            if label.startswith("end of turn"):
                for m in ms:
                    if m.get("kind") == "piece" and m.get("type") == "allied" and m.get("face") != "back":
                        sl = m.get("space") or ""
                        pairs_ = {DIP._slot(x, y): (x, y) for i, x in enumerate(DIP.MAJORS) for y in DIP.MAJORS[i + 1:]}
                        if sl in pairs_ and DIP.cost_raw(*pairs_[sl]) != "ALLIED":
                            invariant("an alliance marker left after the turn's end (9.2)", f"{label}: {sl}")
            # 4. the private settings: no player reads another's
            for f in FACTIONS:
                pg = api(seat[f], "GET", f"/games/{gid}").json().get("game_variables") or {}
                for k in ("tm_resp_cfg", "tm_esp_private", "tm_window_cfg", "tm_pass_plan", "tm_plans", "tm_impulse_gate"):
                    v = pg.get(k)
                    if isinstance(v, dict) and any(o in v for o in FACTIONS if o != f):
                        invariant(f"{f} reads another player's {k}", label)

        # ── probes: what the rules forbid must be refused ───────────────────
        def probe(name, who, method, path, expect="", **kw):
            """A request the rules forbid, by `who` (a seat faction; kw params may name
            another faction). Accepted is an ILLEGAL finding; the refusal's words are kept."""
            p = kw.pop("params", {}) or {}
            p.setdefault("faction", who)
            res = api(seat[who], method, path, params=p, **kw)
            rec = extra["probes"].setdefault(name, {"tried": 0, "refused": 0, "accepted": 0, "why": {}})
            rec["tried"] += 1
            if res.status_code >= 500:
                finding("CRASH", f"probe {name}: {method} {path.split(f'/games/{gid}', 1)[-1]}", res.text[:300])
            elif res.status_code < 300:
                rec["accepted"] += 1
                g_ = gv()
                hl = api("admin", "GET", f"/games/{gid}/tm/headlines")
                state = {"spring": g_.get("tm_spring"), "winter": g_.get("tm_winter_started_turn"),
                         "headlines": (hl.json() or {}).get("status") if hl.status_code == 200 else hl.status_code,
                         "impulse": {k: (g_.get("tm_impulse") or {}).get(k) for k in ("turn", "n", "current")},
                         "last": ((g_.get("tm_impulse") or {}).get("log") or [])[-2:]}
                finding("ILLEGAL", name, f"{who}: {method} {path.split(f'/games/{gid}', 1)[-1]} "
                        f"{json.dumps(kw.get('json'), default=str)[:200]} -> {res.text[:200]} | state: "
                        + json.dumps(state, default=str)[:600])
            else:
                rec["refused"] += 1
                try:
                    why = str(res.json().get("detail"))
                except Exception:          # noqa: BLE001
                    why = res.text
                why = re.sub(r"\d+", "N", why)[:120]
                rec["why"][why] = rec["why"].get(why, 0) + 1
                if expect and expect.lower() not in why.lower():
                    rec.setdefault("other_reason", 0)
                    rec["other_reason"] += 1
            return res

        def stacks_of(g, f):
            """{space: Counter(cls)} of the land units of player f."""
            from app.castle.games.tm import spring as SP
            from app.castle.games.tm.diplomacy import player_of
            mine = collections.defaultdict(collections.Counter)
            for m in g.get("tm_markers") or []:
                if m.get("kind") != "unit":
                    continue
                cls = SP._cls(m)
                if not cls or player_of(cls.split("|")[0]) != f or m.get("lent_to"):
                    continue
                sid = m.get("space")
                if sid and "." not in sid and not sid.startswith(("war_", "dungeon", "turn_track")):
                    mine[sid][cls] += int(m.get("v") or 1)
            return mine

        def probes_out_of_turn(f):
            """In f's impulse, another player tries what only f may do now."""
            from app.castle.games.tm import impulses as IMP
            g = gv()
            turn = game().get("current_turn") or 1
            if g.get("tm_winter_started_turn") == turn:
                return                      # no impulses in the Winter: the Winter's own checks hold
            op = IMP.open_impulse(g.get("tm_impulse"), turn)
            # the player whose impulse is still open may still act in it (a resource, a move)
            gate = raw_gv()[0].get("tm_impulse_gate")          # private: scrubbed from every player's view
            gate = gate if isinstance(gate, dict) else {}
            others = [x for x in FACTIONS if x != f and not (op and op.get("player") == x)
                      and x != gate.get("next")          # the gate already passed to him: his turn (not a breach)
                      and not IMP.responded(g.get("tm_impulse"), turn, x)]
            if not others:
                return
            o = rnd.choice(others)
            cards = [c for c in hand(o) if (c.get("deck_type") or "main") == "main"
                     and not IMP.out_of_turn_card(c.get("card", {}).get("card_natural_id"), c.get("card", {}).get("card_type"))]
            if cards:
                c = rnd.choice(cards)
                probe("a card played for CP out of turn", o, "POST", f"/games/{gid}/cards/{c['id']}/play",
                      json={"play_type": "ops", "notes": "audit probe"})
            rcs = [c for c in hand(o) if (c.get("deck_type") or "main") in ("naval", "caravan")]
            if rcs and rnd.random() < 0.5:
                probe("a resource played in another player's impulse (11.0)", o, "POST", f"/games/{gid}/cards/{rcs[0]['id']}/play",
                      json={"play_type": "ops", "notes": "audit probe"})
            st = stacks_of(g, o)
            if st:
                from app.castle.games.tm import engagement as E
                frm = rnd.choice(sorted(st))
                nb = E.neighbours(frm, passes=False)
                if nb:
                    probe("a land move out of turn", o, "POST", f"/games/{gid}/tm/move",
                          json={"from": frm, "to": rnd.choice(nb), "picks": [{"cls": k, "n": n} for k, n in st[frm].items()]})
            probe("an action of the Player Card out of turn", o, "POST", f"/games/{gid}/tm/actions",
                  json={"action": "militia", "choice": next(iter(sorted(st)), "lisbon")})
            # another player's private hand, by asking for it under his name
            probe("another player's hand, asked under his name", o, "GET", f"/games/{gid}/hand", params={"faction": f})
            probe("the free dice roller (not the moderator)", o, "POST", f"/games/{gid}/dice", json={"sides": 6, "count": 1})
            if o != "spain":
                probe("the Spanish extension by another player", o, "POST", f"/games/{gid}/tm/spain-extend",
                      json={"kind": "mesta"})
            # the game's state by hand: the impulse, the map
            imp = copy.deepcopy(raw_gv()[0].get("tm_impulse") or {})
            if imp and imp.get("current") != o:            # a real change (an unchanged value passes)
                imp["current"] = o
                probe("the impulse rewritten by hand (game variables)", o, "PATCH", f"/games/{gid}/variables",
                      json={"game_variables": {"tm_impulse": imp}})
            ms = copy.deepcopy(g.get("tm_markers") or [])
            if ms:
                ms.pop(rnd.randrange(len(ms)))
                probe("the map edited by hand (game variables)", o, "PATCH", f"/games/{gid}/variables",
                      json={"game_variables": {"tm_markers": ms}})
            if g.get("tm_sieges"):
                probe("the sieges rewritten by hand (game variables)", o, "PATCH", f"/games/{gid}/variables",
                      json={"game_variables": {"tm_sieges": {}}})
            probe("the VP record rewritten by hand (game variables)", o, "PATCH", f"/games/{gid}/variables",
                  json={"game_variables": {"tm_vp_record": {str(turn): {o: 99}}}})

        def probes_in_impulse(f, menu):
            """The active player f, with a card played, tries what the rules forbid him."""
            from app.castle.games.tm import engagement as E
            g = gv()
            turn = game().get("current_turn") or 1
            rows = {a["key"]: a for a in menu.get("actions") or []}
            left = (menu.get("budget") or {}).get("left") or 0
            if turn < 3 and f != "portugal":
                probe("a Nao before Turn 3 (not Portugal, 17.4)", f, "POST", f"/games/{gid}/tm/actions",
                      json={"action": "nao", "choice": "built_naos"}, expect="Nao")
            for key, who in (("corsair", "muslim"), ("artillery", None), ("consolidate", "france"), ("north_sea", "france")):
                ok = (who is None and f in ("spain", "france")) or f == who
                ch = (rows.get(key) or {}).get("choices") or []
                if not ok and ch:
                    probe(f"{key} by a player who may not", f, "POST", f"/games/{gid}/tm/actions",
                          json={"action": key, "choice": ch[0]["value"]})
            # another player's units moved
            other = rnd.choice([x for x in FACTIONS if x != f])
            st = stacks_of(g, other)
            if st:
                frm = rnd.choice(sorted(st))
                nb = E.neighbours(frm, passes=False)
                if nb:
                    probe("another player's units moved", f, "POST", f"/games/{gid}/tm/move",
                          json={"from": frm, "to": rnd.choice(nb), "picks": [{"cls": k, "n": n} for k, n in st[frm].items()]})
            # a card of another player's hand, played as one's own
            oc = hand(other)
            if oc:
                probe("another player's card played as one's own", f, "POST", f"/games/{gid}/cards/{oc[0]['id']}/play",
                      json={"play_type": "ops", "notes": "audit probe"})
            # one's own units, to a space far away and inland (no move, no transport reaches it)
            mine = stacks_of(g, f) if g.get("tm_winter_started_turn") != (game().get("current_turn") or 1) else {}
            if mine:                    # (in the Winter units go home by hand, 18.5: no such probe)
                from app.castle.deck_engine import _tm_board_def
                spaces = _tm_board_def()["spaces"]
                frm = rnd.choice(sorted(mine))
                near = {frm}
                ring = {frm}
                for _ in range(3):
                    ring = {y for x in ring for y in E.neighbours(x)} - near
                    near |= ring
                far = sorted(sid for sid, sp in spaces.items() if sid not in near and not sp.get("ports")
                             and sp.get("type") in ("key", "fortified", "strategic", "simple"))
                if far:
                    probe("a land move to a space four or more away", f, "POST", f"/games/{gid}/tm/move",
                          json={"from": frm, "to": rnd.choice(far), "picks": [{"cls": k, "n": n} for k, n in mine[frm].items()]})
            return left

        def probe_over_budget(f, menu):
            """With no CP left, an action that costs CP."""
            rows = {a["key"]: a for a in menu.get("actions") or []}
            for key in ("regular", "militia", "control", "squadron"):
                r = rows.get(key) or {}
                if r.get("free") or r.get("why_not"):
                    continue
                for o in r.get("choices") or []:
                    if not o.get("full"):
                        probe("an action with no CP left", f, "POST", f"/games/{gid}/tm/actions",
                              json={"action": key, "choice": o["value"]}, expect="CP")
                        return

        # ── answering what the server asks ──────────────────────────────────
        def answer_event():
            """A card event waiting for its player's choices: a random legal answer. A form
            seen again (the player went back) is answered with something picked, and the
            way back or out (the value "none") only as a last resort, as a person would."""
            seen = {}
            for _ in range(12):
                g = gv()
                pend = g.get("tm_event") if isinstance(g.get("tm_event"), dict) and g["tm_event"].get("nid") else None
                if not pend:
                    return
                from app.castle.games.tm import events as EV
                by = EV.asks(pend)
                form = pend.get("form") or {}
                sig = (pend.get("nid"), (pend.get("data") or {}).get("step"), tuple(x.get("key") for x in form.get("fields") or []))
                again = seen.get(sig, 0)
                seen[sig] = again + 1
                done = False
                why = ""
                hint = None                         # "amounts that can move: 4" in a refusal: then that many
                for _try in range(14):
                    ans = {}
                    style = ("least" if _try == 0 and not again else "first" if _try <= 1 else "random")   # as a person might: none, the same, any
                    for fld in form.get("fields") or []:
                        lo, hi = int(fld.get("min", 1)), int(fld.get("max", 1))
                        if fld.get("hand"):
                            h = fld["hand"]
                            cards = [c for c in hand(h["of"]) if h.get("of") in seat
                                     and (h.get("resources") or c.get("deck_type", "main") == "main")]   # the resources only when asked
                            ex = set(h.get("exclude") or [])
                            cards = [c for c in cards if not ("home" in ex and c.get("card", {}).get("is_home_card"))
                                     and not ("mandatory" in ex and c.get("card", {}).get("mandatory_event"))
                                     and (not h.get("only") or c["id"] in h["only"])]
                            ids = [c["id"] for c in cards]
                        else:
                            ids = [o["value"] for o in fld.get("options") or []]
                            if "none" in ids and len(ids) > 1 and _try < 10 and again < 3:
                                ids = [v for v in ids if v != "none"]           # back, or no move: a last resort
                        k = min(len(ids), lo if style == "least" else rnd.randint(lo, max(lo, hi)) if _try < 8
                                else rnd.randint(lo, max(lo, min(hi, lo + 2))))   # after refusals, fewer
                        if (style == "first" or (again and again < 3)) and k < 1 and ids:
                            k = 1
                        if hint and fld.get("key") == "units":       # that many of one class only (5.3)
                            by_cls = {}
                            for v in ids:
                                by_cls.setdefault(v.rsplit("|", 1)[0], []).append(v)
                            fit = [vs for vs in by_cls.values() if len(vs) >= hint] or [ids]
                            ids = fit[_try % len(fit)]
                            k, style = min(len(ids), hint), "first"
                        ans[fld["key"]] = (ids[:k] if style != "random" else rnd.sample(ids, k)) if k else []
                        if hi == 1 and ans[fld["key"]]:
                            ans[fld["key"]] = ans[fld["key"]][0]
                    if by not in seat:
                        break
                    res = act(by, "POST", f"/games/{gid}/tm/event", json={"action": "answer", "answers": ans})
                    if res.status_code < 300:
                        done = True
                        break
                    mh = re.search(r"amounts that can move: ([\d, ]+)", res.text)
                    if mh:
                        hint = min(int(x) for x in re.findall(r"\d+", mh.group(1)))   # the smallest fits any leader
                    if res.text[:200] not in why:         # every distinct refusal, for the report
                        why = (why + " || " + res.text[:200])[-900:]
                if not done:
                    finding("STUCK", f"event {pend.get('nid')} waiting for {by}", (form.get("title") or "") + " / " +
                            "; ".join(f"{x.get('key')}[{x.get('min')}-{x.get('max')}] {len(x.get('options') or [])} options"
                                      for x in form.get("fields") or []) + " / last refusal: " + why)
                    moderator(f"/games/{gid}/tm/event", f"event {pend.get('nid')} done by hand", json={"action": "skip"})

        def last_logs(n):
            r = api("admin", "GET", f"/games/{gid}/log")
            d = r.json() if r.status_code == 200 else []
            return [(x.get("action_type"), x.get("action_data")) for x in d[-n:] if isinstance(x, dict)]

        def answer_engagement():
            """A move into the enemy, a battle, an assault, a naval combat or a piracy
            being resolved: each player asked answers, as a person might."""
            from app.castle.games.tm import battle as B
            from app.castle.games.tm import engagement as E
            for _ in range(80):
                g = gv()
                st = g.get("tm_engagement")
                if not st or st.get("step") in (None, "done"):
                    return
                waiting = [p for p in st.get("waiting") or [] if p in seat]
                if st.get("hidden_wait") and st.get("step") in _W.WINDOWS:
                    rg_, _t = raw_gv()
                    window_check(st, rg_.get("tm_engagement") or {})
                    # a player not asked (never, or a condition) may still play into the open window
                    played_unasked = False
                    for p in FACTIONS:
                        mine_ = api(seat[p], "GET", f"/games/{gid}/tm/engagement/mine", params={"faction": p}).json() or {}
                        if mine_.get("asked") or not mine_.get("may_play"):
                            continue
                        offered = ((rg_.get("tm_engagement") or {}).get("pending") or {}).get("cards")
                        bt_ = (rg_.get("tm_engagement") or {}).get("battle") or {}
                        sides_ = {(bt_.get("att") or {}).get("player")} | set((bt_.get("def") or {}).get("players") or [])
                        fit_ = [c for c in _W.fits(st["step"], p) if c in nids(p) and (offered is None or c in offered)
                                and not (c == "TM-051" and bt_ and p not in sides_)]     # Leadership: a side only
                        if not fit_ or rnd.random() > 0.5:
                            continue
                        res_ = api(seat[p], "POST", f"/games/{gid}/tm/engagement", params={"faction": p},
                                   json={"action": "card", "data": {"nid": fit_[0]}})
                        stats["window_unasked_tried"] += 1
                        if res_.status_code < 300:
                            stats["window_unasked_played"] += 1
                            stats[f"card_{fit_[0]}"] += 1
                            if fit_[0] in nids(p):
                                finding("CARD", f"{fit_[0]} played unasked into {st['step']}, still in the hand", p)
                            played_unasked = True
                            break
                        if res_.status_code < 500 and "not playable" not in res_.text.lower() \
                                and "one stack, and up to two" not in res_.text:      # TM-053 asks which militia: none was named
                            finding("WINDOW", f"{st['step']}: may_play said yes, the card was refused", f"{p} {fit_[0]}: {res_.text[:200]}")
                    if played_unasked:
                        continue
                if st.get("hidden_wait"):       # a card window: each player asks, in private, whether he is asked
                    waiting = [p for p in FACTIONS
                               if (api(seat[p], "GET", f"/games/{gid}/tm/engagement/mine", params={"faction": p}).json() or {}).get("asked")]
                if not waiting:
                    if st.get("waiting"):
                        finding("STUCK", f"engagement step {st.get('step')} waits for {st.get('waiting')}", "")
                    else:
                        finding("STUCK", f"engagement step {st.get('step')} waits for nobody",
                                json.dumps({k: st.get(k) for k in ("kind", "step", "pending", "from", "to", "powers")}, default=str)[:400]
                                + " | last: " + json.dumps(last_logs(4), default=str)[:600])
                    moderator(f"/games/{gid}/tm/engagement", f"engagement closed at {st.get('step')}",
                              json={"action": "close", "data": {}})
                    return
                p = waiting[0]
                ctx = st.get("pending") or {}
                cands = [("pass", {}), ("decline", {}), ("done", {}), ("no_charge", {}), ("stay", {}), ("back", {}), ("on", {}),
                         ("relief", {}), ("withdraw", {}), ("resolve", {})]
                step = st.get("step") or ""
                if ctx.get("destinations"):
                    cands.append(("retreat", {"to": ctx["destinations"][0], "inside": []}))
                    cands.append(("", {"to": ctx["destinations"][0], "inside": []}))
                if ctx.get("options"):
                    cands.append(("order", {"power": ctx["options"][0]}))
                    if isinstance(ctx["options"][0], dict):
                        cands.append(("place", {"to": ctx["options"][0].get("to")}))
                if step == "b_losses" and st.get("loss_queue"):
                    lo = st["loss_queue"][0]
                    opts = B.loss_options(g, lo["space"], lo["powers"], lo["n"], lo["first_cav"], lo.get("half", True), lo.get("split", False), lo.get("all_cav", False))
                    if opts:
                        cands.insert(0, ("losses", {"picks": opts[0]}))
                if ctx.get("ask") in ("losses", "n_losses") or step == "losses":
                    n = ctx.get("n") or ((st.get("losses") or {}).get("n")) or 0
                    avail = [dict(x) for x in (ctx.get("avail") or []) if x.get("cls")]
                    if not avail and st.get("losses"):
                        lo = st["losses"]
                        avail = [dict(x) for x in E.picks_of(g, lo["space"], lo["powers"]) if x.get("cls")]
                    picks, left = [], n
                    for x in avail:
                        if left <= 0:
                            break
                        t = min(left, x.get("n", 0))
                        if t:
                            picks.append(dict(x, n=t))
                            left -= t
                    cands.insert(0, ("losses", {"picks": picks}))
                if ctx.get("ask") == "control":          # 12.2: which of his powers gains the space taken
                    cands.insert(0, ("control", {"power": ctx["powers"][0]["value"]}))
                if ctx.get("ids") and ctx.get("keep") is not None:
                    cands.append(("keep", {"keep": ctx["ids"][:ctx["keep"]]}))
                if ctx.get("awards") is not None or "awards" in step:
                    cands.append(("awards", {"awards": ctx.get("awards") or []}))
                if ctx.get("ask") in ("p_awards", "x_awards") and ctx.get("caps") is not None:
                    # 16.4 step 5: the target divides the hits as equally as possible
                    caps = dict(ctx["caps"])
                    kinds = [k for k in caps if caps[k] > 0]
                    rnd.shuffle(kinds)
                    choice = {k: 0 for k in caps}
                    left = min(int(ctx.get("n") or 0), sum(caps.values()))
                    while left > 0 and kinds:
                        for k in sorted(kinds, key=lambda k: choice[k]):
                            if left and choice[k] < caps[k]:
                                choice[k] += 1
                                left -= 1
                        kinds = [k for k in kinds if choice[k] < caps[k]]
                    data_ = {"choice": choice}
                    if choice.get("ship"):
                        ships, need = [], choice["ship"]
                        for x in ctx.get("ships") or []:
                            t = min(need, int(x.get("n") or 0))
                            if t:
                                ships.append({"space": x["space"], "cls": x["cls"], "n": t})
                                need -= t
                        data_["ships"] = ships
                    if choice.get("resource") and ctx.get("colonies"):
                        data_["colonies"] = list(ctx["colonies"])[:choice["resource"]]
                    cands.insert(0, ("awards", data_))
                if ctx.get("leaders"):
                    cands.append(("leader", {"leader": ctx["leaders"][0]}))
                if step.startswith("m_"):
                    cands += [("field", {}), ("refuge", {})] if rnd.random() < 0.5 else [("refuge", {}), ("field", {})]
                # a smarter player: the card that fits, played when held; at times the active choice
                held = nids(p)
                fit = list(ctx.get("cards") or [])
                if not fit:
                    fit = list(_W.fits(step, p)) if step in _W.WINDOWS else []
                if step in _W.WINDOWS or step.startswith(("b_", "a_", "n_")):
                    combat_step = step in ("b_catt", "b_cdef", "a_catt", "a_cdef", "n_catt", "n_cdef")
                    for nid in fit:
                        if nid in held and rnd.random() < (0.9 if combat_step else 0.75):
                            cands.insert(0, ("card", {"nid": nid}))
                            stats["window_cards_tried"] += 1
                            break
                if step == "intercept" and rnd.random() < 0.35:
                    cands.insert(0, ("intercept", {}))
                if step == "avoid" and ctx.get("destinations") and rnd.random() < 0.35:
                    cands.insert(0, ("avoid", {"to": rnd.choice(ctx["destinations"])}))
                if "charge" in step and rnd.random() < 0.5:
                    cands.insert(0, ("charge", {}))
                moved = False
                why = []
                for action, data in cands:
                    if not action:
                        continue
                    res = api(seat[p], "POST", f"/games/{gid}/tm/engagement", params={"faction": p},
                              json={"action": action, "data": data})
                    if res.status_code >= 500:
                        rg, _t = raw_gv()
                        finding("CRASH", f"POST /tm/engagement {action} at {step}", res.text[:200] + " | data: "
                                + json.dumps(data, default=str)[:200] + " | engagement: "
                                + json.dumps(rg.get("tm_engagement"), default=str)[:1500])
                    if res.status_code < 300:
                        moved = True
                        stats["engagement_answers"] += 1
                        if action in ("card", "intercept", "avoid", "charge"):
                            stats[f"engagement_{action}"] += 1
                        if action == "card":
                            stats[f"card_{data['nid']}"] += 1
                            if data["nid"] in nids(p):
                                finding("CARD", f"{data['nid']} played at {step}, still in the hand", p)
                        break
                    why.append(f"{action}: {res.text[:90]}")
                if not moved:
                    finding("STUCK", f"engagement step {step}: no answer found for {p}",
                            json.dumps({k: v for k, v in ctx.items() if k != "avail"})[:250] + " / " + " | ".join(dict.fromkeys(why))[:700])
                    moderator(f"/games/{gid}/tm/engagement", f"engagement closed at {step}",
                              json={"action": "close", "data": {}})
                    return

        def settle():
            for _ in range(5):
                g = gv()
                busy = False
                if isinstance(g.get("tm_event"), dict) and g["tm_event"].get("nid"):
                    answer_event()
                    busy = True
                st = g.get("tm_engagement")
                if st and st.get("step") not in (None, "done"):
                    answer_engagement()
                    busy = True
                for key, path in (("tm_siege_retreats", "siege-retreat"), ("tm_port_retreats", "port-retreat")):     # 15.3, 12.2
                    for x in list(g.get(key) or []):
                        to = list(x.get("destinations") or [])
                        rnd.shuffle(to)
                        for d in to:
                            if x.get("player") in seat and act(x["player"], "POST", f"/games/{gid}/tm/{path}", json={
                                    "space": x["space"], "to": d.get("id") if isinstance(d, dict) else d}).status_code < 300:
                                busy = True
                                break
                gate = raw_gv()[0].get("tm_impulse_gate")     # private: the public state hides it
                if isinstance(gate, dict) and gate.get("waiting"):
                    for p in list(gate["waiting"]):
                        if p not in seat:
                            continue
                        held = nids(p)
                        gc = next((held[n] for n in ("TM-058", "TM-060", "TM-061", "TM-049") if n in held), None)
                        if gc and rnd.random() < 0.4:
                            r = act(p, "POST", f"/games/{gid}/cards/{gc['id']}/play", json={"play_type": "event", "notes": "audit: at the gate"})
                            if r.status_code < 300:
                                stats["gate_cards_played"] += 1
                                answer_event()
                                answer_engagement()
                                continue
                        act(p, "POST", f"/games/{gid}/tm/impulse-gate", json={"action": "pass"})
                        stats["gate_answers"] += 1
                    busy = True
                if g.get("tm_plague"):
                    finding("STUCK", "a Plague move waits for its losses", "")
                    moderator(f"/games/{gid}/mod/clear-pending", "plague cleared", json={"key": "tm_plague", "reason": "audit"})
                    busy = True
                if not busy:
                    return

        # ── the action menu, checked against the action itself ──────────────
        def check_menu(f, menu):
            """Every choice the menu offers must be one the action then carries out."""
            from app.castle.games.tm import actions as A
            g = gv()
            turn = game().get("current_turn") or 1
            left = (menu.get("budget") or {}).get("left") or 0
            for a in menu.get("actions") or []:
                if not a.get("server") or a.get("why_not") or a["key"] not in A.SERVER:
                    continue
                for o in a.get("choices") or []:
                    if o.get("cp") is not None and o["cp"] > left:
                        continue
                    if a.get("cost") is not None and (a.get("cost_min") or a["cost"]) > left and not a.get("free"):
                        continue
                    stats["menu_choices_checked"] += 1
                    try:
                        A.execute(copy.deepcopy(g), turn, f, a["key"], o["value"], pick=lambda xs: sorted(xs)[0],
                                  **({"power": o["powers"][0]["value"]} if o.get("powers") else {}))
                        if o.get("full"):
                            finding("MENU", f"{a['key']} at {o.get('label')} marked without counters, but it builds", f"{f}: {o['full']}")
                    except A.Refused as e:
                        if not o.get("full"):
                            finding("MENU", f"{a['key']} at {o.get('label')}", f"{f}: {e}")
                    except Exception as e:     # noqa: BLE001
                        finding("CRASH", f"actions.execute {a['key']} at {o.get('label')}", f"{f}: {type(e).__name__}: {e}")

        adj = {}

        def neighbours(sid):
            from app.castle.games.tm import engagement as E
            if sid not in adj:
                adj[sid] = E.neighbours(sid)
            return adj[sid]

        def turn_now():
            return game().get("current_turn") or 1

        def war_with(g, f, power):
            """Whether player f is at war with this power, power by power: "muslim" is on no
            Diplomacy Chart, so asked by player Spain never saw Granada as an enemy (r100c)."""
            from app.castle.games.tm import engagement as E
            mine = {"muslim": ("nasrid", "north_africa"), "spain": ("castile", "aragon")}.get(f, (f,))
            return bool(power) and any(E.at_war(g, x, power) for x in mine)

        def front(f, g, turn):
            """The spaces worth taking from powers f is at war with (keys most, the Nasrid keys
            for Spain above all) and each space's distance to the nearest of them."""
            from app.castle.games.tm import engagement as E
            from app.castle.tm_vp import _Map
            mp = _Map(g, turn)
            value = {"key": 8, "strategic": 6, "fortified": 2}      # VP come from keys and strategic spaces (tm_vp)
            targets = {}
            for sid, sp in mp.spaces.items():
                if not mp.in_play(sp):
                    continue
                who = mp.controller(sid)
                pl = mp.player_of(who)
                if pl == f:
                    continue
                if pl and war_with(g, f, who):
                    v = value.get(sp.get("type"), 2)
                    if f == "spain" and who == "nasrid":
                        v *= 1.6
                    if f == "muslim" and who in ("castile", "aragon"):
                        v *= 1.3
                    targets[sid] = v
                elif who in (None, "independent") and sp.get("type") in value:
                    targets[sid] = 1.5
            dist = {t: 0 for t in targets}            # multi-source BFS from the targets
            q = collections.deque(targets)
            while q:
                x = q.popleft()
                if dist[x] >= 7:
                    continue
                for y in neighbours(x):
                    if y not in dist:
                        dist[y] = dist[x] + 1
                        q.append(y)
            return targets, dist

        def enemy_strength(f, g):
            """{space: land units of the players f is at war with}."""
            from app.castle.games.tm import engagement as E
            from app.castle.games.tm import spring as SP
            from app.castle.games.tm.diplomacy import player_of
            out = collections.Counter()
            for m in g.get("tm_markers") or []:
                if m.get("kind") != "unit":
                    continue
                cls = SP._cls(m)
                if not cls or cls.split("|")[1] == "ns":
                    continue
                pl = player_of(cls.split("|")[0])
                if pl and pl != f and war_with(g, f, cls.split("|")[0]):
                    out[m.get("space")] += int(m.get("v") or 1)
            return out

        def a_move(f):
            """A land move of one of this player's stacks. Most often a march: the larger
            stack, with its leaders, one step along the shortest road toward the nearest
            key, strategic or fortified space of a power it is at war with (or an
            independent one); otherwise a step to any neighbour, as before."""
            from app.castle.games.tm import engagement as E
            from app.castle.tm_vp import _Map
            g = gv()
            turn = turn_now()
            mine = {s0: collections.Counter({c: n for c, n in u.items() if c.split("|")[1] != "ns"})
                    for s0, u in stacks_of(g, f).items()}          # land units only: ships move apart (16.1)
            mine = {s0: u for s0, u in mine.items() if u}
            if not mine:
                return None
            mp = _Map(g, turn)
            ms = g.get("tm_markers") or []
            targets, dist = front(f, g, turn)
            enemy_at = enemy_strength(f, g)
            frm = to = None
            if targets and rnd.random() < 0.8:
                best = []
                for s0, units in mine.items():
                    size = sum(units.values())
                    if s0 not in dist:
                        continue
                    # a step closer, never into a stack much stronger than ours (the r100b strategy)
                    steps = [y for y in neighbours(s0) if dist.get(y, 99) < dist[s0] and enemy_at.get(y, 0) <= size * 1.25]
                    if not steps:
                        continue
                    y = rnd.choice(steps)
                    best.append((size * (1.5 if any(m.get("kind") == "leader" and m.get("space") == s0 for m in ms) else 1)
                                 * targets.get(y, 1) / (1 + dist[s0]), s0, y))
                if best:
                    best.sort(reverse=True)
                    _w, frm, to = best[0] if rnd.random() < 0.6 else rnd.choice(best[:4])
                    stats["marches"] += 1
            if frm is None:
                cands = []
                for s0, units in mine.items():
                    size = sum(units.values())
                    for y in E.neighbours(s0, passes=rnd.random() < 0.3):
                        sp = mp.spaces.get(y)
                        if not sp or not mp.in_play(sp):
                            continue
                        w = 1.0 + targets.get(y, 0)
                        pl = mp.player_of(mp.controller(y))
                        if pl and pl != f and not war_with(g, f, mp.controller(y)):
                            w = 0.2            # a power at peace: rarely (the server refuses it)
                        if size < 3:
                            w *= 0.5
                        cands.append((w, s0, y))
                if not cands:
                    return None
                tot = sum(w for w, _, _ in cands)
                x = rnd.random() * tot
                for w, frm, to in cands:
                    x -= w
                    if x <= 0:
                        break
            units = mine[frm]
            garrison = frm in mp.spaces and mp.spaces[frm].get("type") in ("key", "fortified") and sum(units.values()) > 2
            from app.castle.games.tm import spring as SP
            from app.castle.games.tm.diplomacy import player_of as _pof
            lids = [m["id"] for m in ms if m.get("kind") == "leader" and m.get("space") == frm and rnd.random() < 0.95
                    and not (SP._d()["leaders"].get(m["id"]) or {}).get("naval")
                    and _pof((SP._d()["leaders"].get(m["id"]) or {}).get("power") or "") in (f, None)]
            # 5.0: no more than the leaders command (4 without one), one cavalry more; the best units first
            lim, bonus = SP.formation_limit([{"id": x} for x in lids], [])
            has_cav = any(c.split("|")[1] == "cav" for c in units)
            room = lim + (bonus if has_cav else 0)
            rank = lambda c: {"cav": 0, "order": 1, "reg": 1, "art": 3}.get(c.split("|")[1], 1 if c.endswith("|R") else 2)
            picks = []
            for c in sorted(units, key=rank):
                n = units[c]
                if garrison and "|inf|M" in c and n >= 1:      # a militia stays to hold the fortress
                    n -= 1
                    garrison = False
                if c.split("|")[1] != "art":
                    n = min(n, room)
                    room -= n
                if n > 0:
                    picks.append({"cls": c, "n": n})
            if not picks:
                return None
            picks += [{"item": {"kind": "leader", "id": x}} for x in lids]
            stats["moves_tried"] += 1
            res = act(f, "POST", f"/games/{gid}/tm/move", json={"from": frm, "to": to, "picks": picks})
            if res.status_code < 300:
                stats["moves_done"] += 1
            return res

        def voyage(f):
            """A Nao of this player: founds a settlement where it may, else sails on (or
            out of the Built Naos box) to an Ocean Zone next to it."""
            from app.castle.deck_engine import _tm_board_def
            from app.castle.games.tm import ocean_piracy as OP
            g, turn = raw_gv()
            d = _tm_board_def()
            naos = [m for m in g.get("tm_markers") or [] if m.get("kind") == "nao" and OP.nao_player(m.get("id"), g) == f
                    and m.get("space") not in (None, "turn_track")]
            if not naos:
                return False
            from app.castle.games.tm import founding as FD
            opts = FD.options(g, turn, f)
            if opts and rnd.random() < 0.7:
                o = rnd.choice(opts)
                r = act(f, "POST", f"/games/{gid}/tm/found-settlement", json={"nao": o["nao"], "colony": o["colony"]})
                stats["settlements_tried"] += 1
                if r.status_code < 300:
                    stats["settlements_founded"] += 1
                    return True
            m = rnd.choice(naos)
            here = m.get("space")
            if here == "built_naos":
                nxt = ["ocean_1", "ocean_2", "ocean_3"]
            else:
                nxt = [e["b"] if e["a"] == here else e["a"] for e in d.get("seaAdjacency") or []
                       if here in (e["a"], e["b"]) and str(e["b" if e["a"] == here else "a"]).startswith("ocean_")]
            if not nxt:
                return False
            r = act(f, "POST", f"/games/{gid}/tm/move", json={"from": here, "to": rnd.choice(nxt),
                                                              "picks": [{"item": {"kind": "nao", "id": m["id"]}}]})
            stats["voyages_tried"] += 1
            if r.status_code < 300:
                stats["voyages"] += 1
                settle()
                return True
            return False

        def extend_with_resource(f):
            """11.0: a naval or caravan resource played to extend the impulse."""
            rcs = [c for c in hand(f) if (c.get("deck_type") or "main") in ("naval", "caravan")]
            if not rcs:
                return False
            c = rnd.choice(rcs)
            r = act(f, "POST", f"/games/{gid}/cards/{c['id']}/play", json={"play_type": "ops", "notes": "audit: extension"})
            stats["resource_extensions_tried"] += 1
            if r.status_code < 300:
                stats["resource_extensions"] += 1
                if c["id"] in {x["id"] for x in hand(f)}:
                    finding("CARD", "a resource played to extend the impulse is still in the hand", f)
                return True
            return False

        def piracy(f):
            """16.4 on the main map, 16.5 by a Nao on the oceans: a target the rules allow most
            often; at times one they only warn about (SOFT: accepted with a warning)."""
            from app.castle.games.tm import piracy as P
            from app.castle.games.tm import ocean_piracy as OP
            from app.castle.games.tm import naval as N
            from app.castle.games.tm import movecheck as MC
            from app.castle.games.tm import engagement as E
            g, turn = raw_gv()
            tries = []
            for zone in MC._seas():
                mine = {q: e for q, e in N.ships(g, zone).items() if E.player_of(q) == f}
                if not mine:
                    continue
                for tgt in P.TARGETS:
                    if P.target_player(tgt) in (None, f):
                        continue
                    reqs = P.requirements(g, turn, zone, f, tgt, False)
                    if any(not r["ok"] and r["refuse"] for r in reqs):
                        continue
                    soft = [r["text"] for r in reqs if not r["ok"]]
                    tries.append((len(soft), "main", zone, tgt, soft))
            for m in g.get("tm_markers") or []:
                if m.get("kind") != "nao" or OP.nao_player(m.get("id"), g) != f or not OP.is_ocean(m.get("space")):
                    continue
                for tgt in FACTIONS:
                    if tgt == f or not OP.settlements(g, m["space"], tgt):
                        continue
                    reqs = OP.requirements(g, turn, m["space"], m["id"], f, tgt, False)
                    if any(not r["ok"] and r["refuse"] for r in reqs):
                        continue
                    tries.append((len([r for r in reqs if not r["ok"]]), "nao", m["id"], tgt, [r["text"] for r in reqs if not r["ok"]]))
            if not tries:
                return False
            tries.sort(key=lambda x: (x[0], rnd.random()))
            n_soft, kind, where_, tgt, soft = tries[0] if rnd.random() < 0.8 else rnd.choice(tries)
            if kind == "main":
                r = act(f, "POST", f"/games/{gid}/tm/piracy", json={"zone": where_, "target": tgt})
            else:
                r = act(f, "POST", f"/games/{gid}/tm/nao-piracy", json={"nao": where_, "target": tgt})
            stats[f"piracy_{kind}_tried"] += 1
            if r.status_code < 300:
                stats[f"piracy_{kind}"] += 1
                if soft:
                    finding("SOFT", f"piracy ({kind}) accepted with a warning only", "; ".join(soft))
                return True
            return False

        def siege_or_assault(f):
            """A siege of f's standing on the map: begun if not recorded, assaulted if it may be."""
            from app.castle.games.tm import engagement as E
            g = gv()
            sg = g.get("tm_sieges") or {}
            mine = {s0: {c: n for c, n in u.items() if c.split("|")[1] != "ns"} for s0, u in stacks_of(g, f).items()}
            mine = {s0: u for s0, u in mine.items() if u}          # land units there (ships besiege nothing)
            for sid, units in mine.items():
                if not E.fortified(g, sid) or sid in sg:
                    continue
                from app.castle.tm_vp import _Map
                mp = _Map(g, game().get("current_turn") or 1)
                pl = mp.player_of(mp.controller(sid))
                if pl and pl != f:
                    r = act(f, "POST", f"/games/{gid}/tm/siege-begin", json={"space": sid})
                    if r.status_code < 300:
                        stats["sieges_begun"] += 1
                        settle()
                        return True
            for sid, siege in sg.items():
                if siege.get("besieger") != f or sid not in mine:
                    continue
                picks = [{"cls": c, "n": n} for c, n in mine[sid].items() if c.split("|")[1] != "ns"]
                picks += [{"item": {"kind": "leader", "id": m["id"]}} for m in g.get("tm_markers") or []
                          if m.get("kind") == "leader" and m.get("space") == sid]
                stats["assaults_tried"] += 1
                r = act(f, "POST", f"/games/{gid}/tm/assault", json={"space": sid, "picks": picks})
                if r.status_code < 300:
                    stats["assaults"] += 1
                    settle()
                    return True
            return False

        def impulse(f, forced=None):
            """One impulse of player f: a card (forced: the one the server asks for), then
            actions while its CP last, then the impulse ended."""
            settle()                                  # the moment before the impulse, answered first
            cards = hand(f)
            if not cards:
                return act(f, "POST", f"/games/{gid}/end-turn")
            if rnd.random() < 0.15:
                probes_out_of_turn(f)
            from app.castle.games.tm import events as _EV
            keep = ("combat", "response")            # kept for the windows while there is another card
            outside = [c for c in cards if (c.get("card") or {}).get("card_type") in keep
                       and (c.get("card") or {}).get("card_natural_id") not in _EV.REGISTRY]
            if forced is None and outside and rnd.random() < 0.2 and (gv().get("tm_engagement") or {}).get("step") in (None, "done"):
                c0 = rnd.choice(outside)
                r0 = probe("a combat or response card played as an event outside its window", f, "POST",
                           f"/games/{gid}/cards/{c0['id']}/play", json={"play_type": "event", "notes": "audit probe"})
                if r0.status_code < 300:
                    settle()
                    work(f)
                    return r0
            main = [c for c in cards if (c.get("deck_type") or "main") == "main"] or cards
            playable = [c for c in main if (c.get("card") or {}).get("card_type") not in keep] or main
            if forced is not None:
                c = forced
            elif rnd.random() < 0.15:
                c = rnd.choice(playable)
            else:
                def worth(c):
                    cd = c.get("card") or {}
                    ops = cd.get("ops_value") or 0
                    ev = cd.get("card_type") in ("home", "mandatory") or (
                        cd.get("card_type") == "event" and cd.get("card_natural_id") in _EV.REGISTRY and ops <= 3)
                    return (ops + (2.5 if ev else 0), rnd.random())
                c = max(playable, key=worth)
            cd = c.get("card") or {}
            if cd.get("card_type") in ("home", "mandatory"):
                kind = "event" if rnd.random() < 0.8 else "ops"
            elif cd.get("card_type") == "event" and cd.get("card_natural_id") in _EV.REGISTRY:
                kind = "event" if rnd.random() < (0.7 if (cd.get("ops_value") or 0) <= 3 else 0.35) else "ops"
            else:
                kind = "event" if rnd.random() < 0.1 else "ops"
            res = act(f, "POST", f"/games/{gid}/cards/{c['id']}/play", json={"play_type": kind, "notes": "audit"})
            if res.status_code >= 300 and kind == "event":
                res = act(f, "POST", f"/games/{gid}/cards/{c['id']}/play", json={"play_type": "ops", "notes": "audit"})
            if res.status_code >= 300:
                if forced is not None:
                    last_pass[f + ":forced"] = f"{cd.get('name')} as {kind}: {res.text[:300]}"
                return act(f, "POST", f"/games/{gid}/end-turn")
            stats["cards_played"] += 1
            settle()
            work(f)
            return res

        def work(f):
            """The actions of f's impulse under way while its CP last, then the impulse ended."""
            probed = False
            extended = False
            for _ in range(14):                       # (8 left CP unspent; the r100b strategy)
                m = act(f, "GET", f"/games/{gid}/tm/actions")
                if m.status_code >= 300:
                    break
                menu = m.json()
                if rnd.random() < menu_rate:
                    check_menu(f, menu)
                if not probed and rnd.random() < 0.25:
                    probes_in_impulse(f, menu)
                    probed = True
                left = (menu.get("budget") or {}).get("left") or 0
                if left <= 0:
                    if rnd.random() < 0.3:
                        probe_over_budget(f, menu)
                    if not extended and rnd.random() < 0.55 and extend_with_resource(f):
                        extended = True
                        continue
                    break
                if rnd.random() < (0.5 if f == "muslim" else 0.15) and piracy(f):      # corsairs: the Muslim's VP track
                    settle()
                    continue
                if rnd.random() < 0.7 and siege_or_assault(f):
                    continue
                powers_of = {(x["key"], str(o["value"])): o["powers"][0]["value"] for x in menu.get("actions") or []
                             for o in x.get("choices") or [] if o.get("powers")}
                doable = [(x["key"], o["value"]) for x in menu.get("actions") or [] if x.get("server") and not x.get("why_not")
                          for o in x.get("choices") or [] if not o.get("full") and (o.get("cp") is None or o["cp"] <= left)
                          and (x.get("cost") is None or (x.get("cost_min") or x["cost"]) <= left or x.get("free"))]
                roll = rnd.random()
                if roll < {"portugal": 0.45, "spain": 0.3}.get(f, 0.1) and voyage(f):    # settlements and discoveries score
                    settle()
                    continue
                if doable and roll < 0.5:
                    wt = {"control": 6, "unrest": 5, "regular": 2, "militia": 2, "cavalry": 1.5, "marriage": 2,
                          "fortress_main": 1, "squadron": 1, "naval_move": 0.15, "corsair": 3 if f == "muslim" else 1, "nao": 2.5 if turn_now() >= 3 or f == "portugal" else 0.2,
                          "influence": 2, "artillery": 1}
                    _tg, dist_ = front(f, gv(), turn_now())
                    recruit = ("regular", "militia", "cavalry", "artillery")
                    ws = [wt.get(k, 1) * (3.0 / (1 + dist_.get(v, 6)) if k in recruit and isinstance(v, str) else 1) for k, v in doable]
                    from app.castle.deck_engine import _tm_board_def as _bd
                    _sp = _bd()["spaces"]
                    ws = [w * (3 if k == "control" and (_sp.get(v) or {}).get("type") == "strategic" else
                               0.4 if k == "control" else 1) for w, (k, v) in zip(ws, doable)]   # only strategic spaces score
                    k, v = rnd.choices(doable, weights=ws)[0]
                    r2 = act(f, "POST", f"/games/{gid}/tm/actions", json={"action": k, "choice": v, "power": powers_of.get((k, str(v)))})
                    if r2.status_code < 300:
                        stats["actions_done"] += 1
                elif roll < 0.97:
                    a_move(f)
                else:
                    break
                settle()
            # 11.0: the impulse ends when its player says so (the End impulse button)
            g = gv()
            from app.castle.games.tm import impulses as IMP
            op = IMP.open_impulse(g.get("tm_impulse"), game().get("current_turn") or 1)
            if op and op.get("player") == f:
                r = act(f, "POST", f"/games/{gid}/tm/impulse/done")
                if r.status_code < 300:
                    stats["impulses_ended"] += 1
                settle()
            check_invariants(f"after an impulse of {f}")

        def current_player():
            g = game()
            st = (g.get("game_variables") or {}).get("tm_impulse") or {}
            if st.get("turn") == (g.get("current_turn") or 1) and st.get("current"):
                return st["current"]
            return None

        # ── the phases ──────────────────────────────────────────────────────
        allied_now = {}                     # (a, b) -> the turn they allied in a deal, for the loans

        def deal_terms(cur, to, o):
            """A deal from what the page offers (9.1, 9.2): one or two of its terms."""
            from app.castle.games.tm import diplomacy as DIP
            kinds = [k for k, ok in (("alliance", o.get("alliance")), ("peace", o.get("peace")), ("space", o.get("spaces")),
                                     ("cards", True), ("resources", True), ("influence", True)) if ok]
            terms = []
            k = rnd.choices(kinds, weights=[{"alliance": 4, "peace": 3, "space": 2}.get(x, 1) for x in kinds])[0]
            give, take = (cur, to) if rnd.random() < 0.5 else (to, cur)
            if k == "alliance":
                a, b = rnd.choice(o["alliance"])
                if [a, b] in o.get("peace") or (a, b) in [tuple(x) for x in o.get("peace") or []]:
                    terms.append({"kind": "peace", "a": a, "b": b})
                terms.append({"kind": "alliance", "a": a, "b": b})
                fl = [x for x in o.get("fleets") or [] if x["power"] in (a, b) and (b if x["power"] == a else a) in x.get("to", [])]
                if fl and rnd.random() < 0.7:
                    x = rnd.choice(fl)
                    terms.append({"kind": "loan", "from": x["power"], "to": b if x["power"] == a else a, "space": x["space"],
                                  "n": rnd.randint(1, x["n"])})
            elif k == "peace":
                a, b = rnd.choice(o["peace"])
                terms.append({"kind": "peace", "a": a, "b": b})
            elif k == "space":
                x = rnd.choice(o["spaces"])
                terms.append({"kind": "space", "id": x["id"], "from": x["from"], "to": x["to"]})
            elif k in ("cards", "resources"):
                terms.append({"kind": k, "from": give, "to": take, "n": rnd.randint(1, 2)})
            else:
                ms_ = [m for m, inf in (o.get("influence") or {}).items() if (inf or {}).get(give, 0) >= 1]
                if not ms_:
                    return [{"kind": "cards", "from": give, "to": take, "n": 1}]
                terms.append({"kind": "influence", "from": give, "to": take, "minor": rnd.choice(ms_), "n": 1})
            return terms

        def deal_probes(cur, to, o):
            """9.1 and 9.2: deals the rules forbid, which the server must refuse when announced."""
            from app.castle.games.tm import diplomacy as DIP
            from app.castle.tm_vp import _Map
            g = gv()
            turn = turn_now()
            pw = lambda pl: DIP.powers_of(g, pl)
            path = f"/games/{gid}/diplomacy/propose"
            body = lambda terms: {"from_faction": cur, "to_faction": to, "text": "audit probe", "terms": terms}
            done = []
            # a loan without the alliance in the same deal (9.2), between powers not allied
            for x in o.get("fleets") or []:
                r_ = next((q for q in x.get("to") or [] if DIP.relation(g, x["power"], q) != "allied"), None)
                if r_ and DIP.player_of(r_) != DIP.player_of(x["power"]):
                    probe("a loan of squadrons without an alliance (9.2)", cur, "POST", path,
                          json=body([{"kind": "loan", "from": x["power"], "to": r_, "space": x["space"], "n": 1}]))
                    done.append("loan")
                    break
            # a loan later in the turn than the alliance it goes with (9.2: announced with it)
            for (a, b), t_ in list(allied_now.items()):
                if t_ != turn or {DIP.player_of(a), DIP.player_of(b)} != {cur, to}:
                    continue
                x = next((x for x in o.get("fleets") or [] if x["power"] in (a, b)), None)
                if x:
                    probe("a loan announced after the alliance, in another deal (9.2)", cur, "POST", path,
                          json=body([{"kind": "loan", "from": x["power"], "to": b if x["power"] == a else a, "space": x["space"], "n": 1}]))
                    done.append("late loan")
                    break
            # loans both ways in one deal (9.2)
            for a, b in [tuple(x) for x in o.get("alliance") or []]:
                fa = next((x for x in o.get("fleets") or [] if x["power"] == a), None)
                fb = next((x for x in o.get("fleets") or [] if x["power"] == b), None)
                if fa and fb:
                    pre = [{"kind": "peace", "a": a, "b": b}] if [a, b] in o.get("peace") or (a, b) in [tuple(y) for y in o.get("peace") or []] else []
                    probe("squadrons lent both ways between two players (9.2)", cur, "POST", path,
                          json=body(pre + [{"kind": "alliance", "a": a, "b": b},
                                           {"kind": "loan", "from": a, "to": b, "space": fa["space"], "n": 1},
                                           {"kind": "loan", "from": b, "to": a, "space": fb["space"], "n": 1}]))
                    done.append("both ways")
                    break
            # an alliance between powers at war, without the peace in the same deal (9.2)
            for a in pw(cur):
                for b in pw(to):
                    if a in DIP.MAJORS and b in DIP.MAJORS and DIP.relation(g, a, b) == "war":
                        probe("an alliance between powers at war, with no peace (9.2)", cur, "POST", path,
                              json=body([{"kind": "alliance", "a": a, "b": b}]))
                        done.append("alliance at war")
                        break
                if "alliance at war" in done:
                    break
            # a space yielded where 9.1 a) to f) does not allow it
            mp = _Map(g, turn)
            offered = {(x["id"], x["from"], x["to"]) for x in o.get("spaces") or []}
            cands = [(sid, mp.controller(sid), q) for sid in mp.spaces if mp.in_play(mp.spaces[sid])
                     and DIP.player_of(mp.controller(sid) or "") == cur for q in pw(to)]
            cands = [c for c in cands if c not in offered and c[1] in DIP.MAJORS + ("castile", "aragon")]
            if cands:
                sid, f_, r_ = rnd.choice(cands)
                probe("a space yielded where 9.1 a) to f) does not allow it", cur, "POST", path,
                      json=body([{"kind": "space", "id": sid, "from": f_, "to": r_}]))
                done.append("space")
            # three cards at once (9.1: two at most)
            probe("three cards given in one turn (9.1: two at most)", cur, "POST", path,
                  json=body([{"kind": "cards", "from": cur, "to": to, "n": 3}]))
            return done

        def tm_ready():
            """TM: the negotiation first (games/tm/negotiation.py): every player but one says
            Ready, so the announcements may begin. True when it just did so."""
            n = api("admin", "GET", f"/games/{gid}/diplomacy/negotiation")
            if n.status_code != 200:
                return False
            n = n.json()
            if not n.get("enabled") or n.get("over"):
                return False
            for f in [x for x in n["order"] if x not in n["ready"]][:max(n["needed"] - len(n["ready"]), 0)]:
                act(f, "POST", f"/games/{gid}/diplomacy/ready", json={"faction": f})
            return True

        def plan_ahead():
            """Now and then a player decides ahead of his turn (castle/tm_plans.py, 26 Dec 2026)."""
            f = rnd.choice(list(seat))
            if f not in ("muslim", "portugal", "spain", "france") or rnd.random() < 0.5:
                return
            w = api(seat[f], "GET", f"/games/{gid}/tm/waiting", params={"faction": f}).json() or {}
            for k, x in (w.get("my_plans") or {}).items():
                if x.get("dropped") is not None:
                    stats["plans_dropped"] += 1
                    refused[("a decision ahead dropped", x["dropped"][:140])] += 1
                    api(seat[f], "DELETE", f"/games/{gid}/tm/plan", params={"faction": f, "what": k})
            for what in (w.get("may_plan") or []) + (["winter"] if w.get("winter_ahead") and "winter" not in (w.get("my_plans") or {}) else []):
                body = {"what": what, "none": True}
                if what == "winter":
                    info = api(seat[f], "GET", f"/games/{gid}/tm/replacements").json()
                    body = {"what": what, "picks": {pw: {"space": rnd.choice(o["spaces"]), "kind": rnd.choice(o["kinds"])}
                                                    for pw, o in ((info.get("options") or {}).get(f) or {}).items()}}
                elif what == "war" and rnd.random() < 0.5:
                    pick = war_to_declare(f, (tm_view(f) or {}).get("ahead") or {})
                    body = dict(pick, what=what) if pick else body
                elif what == "troops" and rnd.random() < 0.7:
                    v = api(seat[f], "GET", f"/games/{gid}/tm/spring", params={"faction": f}).json() or {}
                    body = {"what": what, "plans": troop_plans((v.get("ahead") or {}).get("troops") or [])}
                r = act(f, "POST", f"/games/{gid}/tm/plan", json=body)
                stats["plans_made" if r.status_code < 300 else "plans_refused"] += 1
                if r.status_code >= 300 and body.get("none"):
                    finding("STUCK", f"cannot leave decided: no {what}", r.text[:200])
            settle()

        def troop_plans(rows):
            plans = []
            for row in rows:
                keys = [k for k in row.get("keys") or [] if k.get("dests") and k.get("classes")]
                k = rnd.choice(keys) if keys and rnd.random() >= 0.3 else None
                c = rnd.choice(k["classes"]) if k else None
                if not c or c.get("needs_multi"):
                    plans.append({"power": row["power"], "skip": True})
                    continue
                plans.append({"power": row["power"], "origin": k["id"], "units": {c["cls"]: c["options"][0]},
                              "leaders": [], "dest": rnd.choice(k["dests"])["id"]})
            return plans

        def diplomacy():
            from app.castle.games.tm import diplomacy as DIP
            proposed = set()
            for _ in range(30):
                d = api("admin", "GET", f"/games/{gid}/diplomacy")
                if d.status_code != 200 or d.json().get("status") != "active":
                    return
                d = d.json()
                cur = d.get("current_proposer_faction")
                if cur not in seat:
                    return
                if tm_ready():
                    continue
                for pr in d.get("proposals") or []:
                    if pr.get("to_faction") == cur and pr.get("status") == "pending":
                        yes = "audit probe" not in (pr.get("text") or "") and rnd.random() < 0.65
                        r = act(cur, "POST", f"/games/{gid}/diplomacy/proposals/{pr['id']}/respond", json={"accept": yes})
                        if yes and r.status_code < 300:
                            stats["deals_confirmed"] += 1
                            for t_ in (DEALS.get(pr["id"]) or []):
                                if t_.get("kind") == "alliance":
                                    allied_now[(t_["a"], t_["b"])] = turn_now()
                if (cur, turn_now()) not in proposed:
                    proposed.add((cur, turn_now()))
                    others = [x for x in FACTIONS if x != cur]
                    to = rnd.choice(others)
                    o = act(cur, "GET", f"/games/{gid}/diplomacy/tm-deal-options", params={"to": to, "faction": cur})
                    if o.status_code == 200:
                        o = o.json()
                        if rnd.random() < 0.5:
                            stats["deal_probes"] += len(deal_probes(cur, to, o)) + 1
                        for _k in range(rnd.choice((1, 1, 2))):
                            terms = deal_terms(cur, to, o)
                            r = act(cur, "POST", f"/games/{gid}/diplomacy/propose",
                                    json={"from_faction": cur, "to_faction": to, "text": "audit deal", "terms": terms})
                            stats["deals_proposed"] += 1
                            if r.status_code < 300:
                                stats["deals_announced"] += 1
                                mine_ = [x for x in r.json().get("proposals") or [] if x.get("from_faction") == cur
                                         and x.get("to_faction") == to and x.get("status") == "pending"]
                                if mine_:
                                    DEALS[max(x["id"] for x in mine_)] = terms
                            else:
                                stats["deals_refused"] += 1
                                refused[("deal from the offered options", r.text[:140])] += 1
                act(cur, "POST", f"/games/{gid}/diplomacy/end-round")

        def tm_view(f=None):
            r = api(seat[f] if f else "admin", "GET", f"/games/{gid}/tm/diplomacy", params={"faction": f} if f else {})
            return r.json() if r.status_code == 200 and isinstance(r.json(), dict) else None

        def war_to_declare(f, war):
            """A declaration this player would make, or None: one target whose spaces border
            its own (a major power or a minor), paid with its cheapest cards."""
            from app.castle.tm_vp import _Map
            opts = [o for o in war.get("options") or [] if o.get("cost") is not None]
            cards = sorted(war.get("pay_cards") or [], key=lambda c: (c.get("cp") or 0))
            granada = f == "spain" and any(o.get("target") == "nasrid" for o in opts)
            if not opts or not cards or rnd.random() > (0.85 if granada else 0.45):
                return None
            g = gv()
            mp = _Map(g, turn_now())
            mine = {sid for sid in mp.spaces if mp.player_of(mp.controller(sid)) == f}
            # the r100c strategy: the VP within reach (keys and strategic spaces next to ours), Granada first for Spain
            worth = {"key": 8, "strategic": 6}
            border = collections.Counter()
            for sid in mine:
                for y in neighbours(sid):
                    if y in mp.spaces and y not in mine:
                        border[mp.controller(y)] += worth.get(mp.spaces[y].get("type"), 1)
            if f == "spain":
                border["nasrid"] *= 2
            scored = sorted(opts, key=lambda o: (-(border.get(o.get("target"), 0) + rnd.random()) / (1 + 0.3 * o["cost"]), o["cost"]))
            o = scored[0] if rnd.random() < 0.75 else rnd.choice(opts)
            wp = next((c for c in cards if c.get("war_prep")), None)
            if wp:
                return {"decls": [{"by": o["by"], "target": o["target"]}], "pay_ids": [wp["id"]]}
            pay, tot = [], 0
            for c in cards:
                if tot >= o["cost"]:
                    break
                pay.append(c["id"])
                tot += c.get("cp") or 0
            if tot < o["cost"]:
                return None
            return {"decls": [{"by": o["by"], "target": o["target"]}], "pay_ids": pay}

        def ransom_and_war():
            for _ in range(60):
                settle()
                v = tm_view()
                if not v or v.get("stage") in (None, "done"):
                    return
                if v["stage"] == "ransom":
                    moved = False
                    for c in v.get("captives") or []:
                        if c.get("status") == "open" and c.get("owner") in seat:
                            r = act(c["owner"], "POST", f"/games/{gid}/tm/diplomacy/ransom", json={"leader": c["id"], "action": "keep"})
                            moved = moved or r.status_code < 300
                    for c in v.get("captives") or []:
                        if c.get("status") == "kept" and c.get("captor") in seat and c.get("roll") is None:
                            act(c["captor"], "POST", f"/games/{gid}/tm/diplomacy/benefit", json={"leader": c["id"], "action": "skip"})
                            moved = True
                    if not moved:
                        return
                    continue
                w = v.get("war") or {}
                step, cur = w.get("step"), w.get("current")
                if step == "muslim_join":
                    act("muslim", "POST", f"/games/{gid}/tm/diplomacy/muslim-join", json={"yes": rnd.random() < 0.5})
                    continue
                if step == "intervene":
                    winner = (w.get("cur") or {}).get("winner")
                    if winner in seat:
                        act(winner, "POST", f"/games/{gid}/tm/diplomacy/intervene", json={"yes": rnd.random() < 0.4})
                        continue
                    return
                if step == "declare" and cur in seat:
                    plan_ahead()
                    if (((tm_view() or {}).get("war") or {}).get("current")) != cur:
                        continue
                    mine = tm_view(cur) or {}
                    body = {"decls": [], "pay_ids": []}
                    pick = war_to_declare(cur, mine.get("war") or {})
                    if pick:
                        body.update(pick)
                        r = act(cur, "POST", f"/games/{gid}/tm/diplomacy/declare", json=body)
                        if r.status_code < 300:
                            stats["wars_declared"] += len(pick["decls"])
                            continue
                        body.update({"decls": [], "pay_ids": []})
                    act(cur, "POST", f"/games/{gid}/tm/diplomacy/declare", json=body)
                    continue
                return

        last_head = {}
        DEALS = {}

        def headlines():
            for _ in range(30):
                plan_ahead()
                r = api("admin", "GET", f"/games/{gid}/tm/headlines")
                if r.status_code != 200:
                    return
                ph = r.json()
                if ph["status"] == "pending":
                    moved = False
                    for sub in ph["submissions"]:
                        f = sub.get("faction")
                        if sub.get("has_submitted") or f not in seat:
                            continue
                        main = [c for c in hand(f) if c.get("deck_type", "main") == "main"]
                        cs = [c for c in main if not c.get("card", {}).get("is_home_card")] or main
                        if len(cs) < 2:
                            cs = main
                        if len(cs) < 2:
                            finding("STUCK", f"headlines: {f} has fewer than two cards", len(cs))
                            continue
                        heads = [c for c in cs if (c.get("card") or {}).get("card_type") in ("home", "mandatory", "event")] \
                            or [c for c in main if (c.get("card") or {}).get("card_type") in ("home", "mandatory", "event")]   # 10: a Home card may
                        if not heads:
                            finding("STUCK", f"headlines: {f} has no card that may be a Headline",
                                    [(c.get("card") or {}).get("card_type") for c in main])
                            continue
                        for _try in range(4):
                            h = rnd.choice(heads)
                            # the support may not be a Mandatory Event (10); a Home card may
                            sup = [c for c in main if c is not h and (c.get("card") or {}).get("card_type") != "mandatory"]
                            if not sup:
                                finding("STUCK", f"headlines: {f} has no card that may support a Headline",
                                        [(c.get("card") or {}).get("card_type") for c in main])
                                break
                            pref = [c for c in sup if c in cs]
                            sp = rnd.choice(pref or sup)
                            rs = act(f, "POST", f"/games/{gid}/tm/headlines/submit",
                                     json={"headline_card_instance_id": h["id"], "support_card_instance_id": sp["id"]})
                            if rs.status_code < 300:
                                moved = True
                                break
                            last_head["why"] = f"{f} submit: {rs.text[:300]}"
                    if not moved:
                        return
                    continue
                if ph["status"] != "revealed":
                    return
                es = ph.get("extra_state") or {}
                w = es.get("waiting")
                if w in seat:
                    settle()
                    m = act(w, "GET", f"/games/{gid}/tm/actions")
                    if m.status_code < 300:
                        check_menu(w, m.json())
                    given = [e for e in (gv().get("tm_impulse") or {}).get("log") or []
                             if e.get("kind") == "granted" and not e.get("done")]
                    if given:                     # the CP this headline gives another player: he spends and ends them
                        g_ = given[-1]["player"]
                        m = act(g_, "GET", f"/games/{gid}/tm/actions")
                        if m.status_code < 300:
                            check_menu(g_, m.json())
                        act(g_, "POST", f"/games/{gid}/tm/impulse/done")
                        settle()
                    act(w, "POST", f"/games/{gid}/tm/headlines/end-impulse")
                    settle()
                    continue
                f = ph.get("current_rank_faction")
                if f not in seat:
                    return
                if es.get("rank2_outcome") == "admin_tradeoff" and not es.get("rank2_admin_tradeoff"):
                    r2 = next((x.get("faction") for x in ph["submissions"] if x.get("rank") == 2), None)
                    if r2 in seat and act(r2, "POST", f"/games/{gid}/tm/headlines/admin-tradeoff",
                                          json={"accept": rnd.random() < 0.5}).status_code < 300:
                        continue
                if ph["current_rank"] == 4:
                    # a marker one space up or down, as a person tries; a marker at its end is
                    # refused, so others; at worst "you may": no move at all
                    mp = list(ph.get("minor_powers") or [])
                    rnd.shuffle(mp)
                    tries = [{"minor_power": m, "delta": dl} for m in mp[:3] for dl in rnd.sample([1, -1], 2)] + [{"skip": True}]
                    r = None
                    for body in tries:
                        r = act(f, "POST", f"/games/{gid}/tm/headlines/pick-minor-power", json=body)
                        if r.status_code < 300:
                            break
                    if r is None or r.status_code >= 300:
                        last_head["why"] = f"{f} pick-minor-power: {(r.text if r is not None else '')[:300]}"
                        return
                    continue
                r = act(f, "POST", f"/games/{gid}/tm/headlines/play-current", json={"notes": "audit"})
                if r.status_code >= 300:
                    last_head["why"] = f"{f} play-current: {r.text[:300]} | extra: {json.dumps(es, default=str)[:300]}"
                    return
                settle()

        def spring():
            for _ in range(40):
                plan_ahead()
                v = api("admin", "GET", f"/games/{gid}/tm/spring").json() or {}
                cur, stage = v.get("current"), v.get("stage")
                if stage not in ("naval", "troops") or cur not in seat:
                    return
                mine = api(seat[cur], "GET", f"/games/{gid}/tm/spring", params={"faction": cur}).json() or {}
                if stage == "naval":
                    o = mine.get("naval") or {}
                    out, oceans = o.get("out") or [], o.get("oceans") or []
                    body = {"frm": rnd.choice(out)["id"], "to": rnd.choice(oceans)["id"]} if out and oceans and rnd.random() < 0.5 \
                        else {"frm": None, "to": None}
                    if act(cur, "POST", f"/games/{gid}/tm/spring/naval", json=body).status_code >= 300 and body["frm"]:
                        act(cur, "POST", f"/games/{gid}/tm/spring/naval", json={"frm": None, "to": None})
                    continue
                plans = troop_plans(mine.get("troops") or [])
                if act(cur, "POST", f"/games/{gid}/tm/spring/deploy", json={"plans": plans}).status_code >= 300:
                    if act(cur, "POST", f"/games/{gid}/tm/spring/deploy",
                           json={"plans": [{"power": p["power"], "skip": True} for p in plans]}).status_code >= 300:
                        finding("STUCK", f"spring deployment: {cur} cannot even skip", "")
                        return

        def preludes():
            where["phase"] = "diplomacy"
            diplomacy()
            ransom_and_war()
            if (tm_view() or {}).get("stage") not in (None, "done"):
                finding("STUCK", f"diplomacy stage {(tm_view() or {}).get('stage')} left open", "")
                moderator(f"/games/{gid}/tm/diplomacy/skip", "diplomacy skipped", json={})
            where["phase"] = "headlines"
            last_head.clear()
            headlines()
            r = api("admin", "GET", f"/games/{gid}/tm/headlines")
            if r.status_code == 200 and r.json().get("status") in ("pending", "revealed"):
                finding("STUCK", f"headlines left {r.json().get('status')}", f"rank {r.json().get('current_rank')}: {last_head.get('why', '')}")
            where["phase"] = "spring"
            spring()
            v = api("admin", "GET", f"/games/{gid}/tm/spring").json() or {}
            if v.get("stage") in ("naval", "troops"):
                finding("STUCK", f"spring left at {v.get('stage')} ({v.get('current')})", "")
                moderator(f"/games/{gid}/tm/spring/skip", "spring skipped", json={})

        last_pass = {}

        def pass_out(f):
            """A player passes; if the server asks for a card first, it is played."""
            for _ in range(5):
                r = act(f, "POST", f"/games/{gid}/end-turn")
                if r.status_code < 300 or "already passed" in r.text:
                    return True
                m = re.search(r"Must play before passing: ([^\"]+?)\"", r.text)
                cards = hand(f)
                if m and cards:
                    names = [x.strip() for x in m.group(1).split(",")]
                    # a card's name may hold a comma ("War of Brittany, the mad war"): match the whole list
                    c = next((c for c in cards if c.get("card", {}).get("name") and c["card"]["name"] in m.group(1)), cards[0])
                    r_ = impulse(f, forced=c)        # an impulse of its own, ended as any other
                    last_pass[f] = f"asked to play {names} first; " + last_pass.pop(f + ":forced", "") + " | " + (getattr(r_, "text", "") or "")[:200]
                    return "played"
                m = re.search(r"(?:Discard|Play) (\d+)(?: more)? before passing", r.text)
                if m and cards:
                    # a card too many is played, in an impulse of its own: no player discards by himself (26 Dec 2026)
                    c = next((c for c in cards if not c.get("card", {}).get("is_home_card")), cards[0])
                    impulse(f, forced=c)
                    return "played"
                last_pass[f] = r.text[:300]
                return False
            last_pass[f] = "still asked to play or discard after 5 tries: " + r.text[:250]
            return False

        def action_phase():
            from app.castle.games.tm import impulses as IMP
            where["phase"] = "action"
            done = set()
            for k in range(impulses + 40):
                f = current_player()
                if f is None:
                    live = [x for x in FACTIONS if x not in done]
                    if not live:
                        break
                    f = live[0]
                if len(done) == len(FACTIONS):
                    break
                cards = hand(f)
                if k >= impulses or f in done or not cards or (len(cards) <= 1 and rnd.random() < 0.5) or rnd.random() < 0.04:
                    r = pass_out(f)
                    if r is True:
                        done.add(f)
                        stats["passes"] += 1
                        continue
                    if r == "played":
                        continue
                    break
                rg, _t = raw_gv()
                op = IMP.open_impulse(rg.get("tm_impulse"), _t)
                if op and op.get("player") in seat:
                    stats["impulses_resumed"] += 1
                    work(op["player"])           # an impulse under way (Strategic Anticipation...): its player acts in it
                    continue
                impulse(f)
            left_, res_ = [f for f in FACTIONS if f not in done], {}
            for _round in range(3):              # in the gate's order: a card to play first waits for its turn (r100d)
                gate_ = raw_gv()[0].get("tm_impulse_gate") or {}
                nxt_ = gate_.get("next") if isinstance(gate_, dict) else None
                if nxt_ in left_:
                    i_ = left_.index(nxt_)
                    left_ = left_[i_:] + left_[:i_]
                for f in list(left_):
                    r = pass_out(f)
                    for _again in range(6):       # a card it had to play first (a Mandatory Event): then pass
                        if r != "played":
                            break
                        r = pass_out(f)
                    res_[f] = r
                    if r is True:
                        left_.remove(f)
                if not left_:
                    break
            ended_ = (game().get("status") or "active") != "active"      # a domination ended the game meanwhile
            for f in FACTIONS:
                r = res_.get(f, True)
                if r is not True and not ended_:
                    rg, _t = raw_gv()
                    finding("STUCK", f"{f} cannot pass at the end of the Action Phase", last_pass.get(f, "") + " | state: " + json.dumps(
                        {k: rg.get(k) for k in ("tm_impulse", "tm_impulse_gate", "tm_event", "pending_witchcraft", "tm_plague")}
                        | {"engagement": (rg.get("tm_engagement") or {}).get("step")}, default=str)[:900])

        def res_choice(it, p):
            """A legal answer to a winter choice: the militia that disband, each resource's result."""
            if it["key"].startswith("disband:"):
                pool = [sid for sid, n in (it.get("eligible") or {}).items() for _ in range(int(n))]
                rnd.shuffle(pool)
                out = {}
                for sid in pool[:int(p.get("lost") or 0)]:
                    out[sid] = out.get(sid, 0) + 1
                return out
            cols, left = list(p.get("colonies") or []), list(p.get("left") or [])
            if it["key"].startswith("caravan:"):
                return {cols[0]: rnd.choice(left)} if cols and left else {}
            rnd.shuffle(left)
            return dict(zip(cols, left))

        def winter():
            where["phase"] = "winter"
            settle()
            for f in FACTIONS:      # can a player do the forced events, the rolls and the advance?
                r = act(f, "POST", f"/games/{gid}/tm/apply-forced-events")
                if r.status_code < 300:
                    break
            else:
                moderator(f"/games/{gid}/tm/apply-forced-events", "apply forced events")
            settle()
            for _ in range(60):
                rs = api("admin", "GET", f"/games/{gid}/tm/resources")
                todo = [it for it in (rs.json().get("items") if rs.status_code == 200 else []) if not it.get("done")]
                if not todo:
                    break
                progressed = False
                why = {}
                # rule 18's order: each item by its player; those CASTLE rolls itself after the fleets wait
                for it in sorted(todo, key=lambda it: (bool(it.get("auto_wait")), bool(it.get("pending")))):
                    who = it.get("player") or it.get("faction")
                    if who not in seat:
                        continue
                    p = it.get("pending")
                    if p:
                        sent = res_choice(it, p)
                        r = act(who, "POST", f"/games/{gid}/tm/resources/assign", json={"key": it["key"], "assign": sent})
                    elif it.get("auto_wait"):
                        continue
                    else:
                        body = {"key": it["key"]}
                        if it.get("kind") == "fleet" and it.get("fleet"):     # 18.7 as the UI sends it: a plan
                            f = it["fleet"]
                            naos = {}
                            for n in f.get("naos") or []:
                                free = [t["id"] for t in n.get("settlements") or [] if f"settlement:{t['id']}" not in naos.values()]
                                naos[n["id"]] = (f"settlement:{free[0]}" if free
                                                 else "built" if n.get("loot") or rnd.random() < 0.6 else "stay")
                            body["opts"] = {"plan": {"naos": naos}}
                        if it.get("kind") == "caravan_send" and len(it.get("options") or []) > 1:
                            body["opts"] = {"choice": rnd.randrange(len(it["options"]))}     # which caravans arrive
                        r = act(who, "POST", f"/games/{gid}/tm/resources/roll", json=body)
                        if r.status_code >= 300 and "go home first" in r.text:      # 18.5: the server's own plan
                            r = act(who, "POST", f"/games/{gid}/tm/resources/roll", json={"key": it["key"], "opts": {"plan": {}}})
                    if r.status_code < 300:
                        stats["winter_steps"] += 1
                        progressed = True
                        settle()
                        break
                    why[it["key"]] = r.text[:300] + (f" | sent {json.dumps(sent)[:200]} for {json.dumps(it.get('eligible'))[:200]}"
                                                     if p else "")
                if progressed:
                    plan_ahead()
                    continue
                # the item that blocks: the first a player was refused, else the first left
                it = next((x for x in todo if x["key"] in why), todo[0])
                finding("STUCK", f"winter item {it.get('kind')} no player can do"
                        + (" (waits for CASTLE)" if it.get("auto_wait") else " (a choice pending)" if it.get("pending") else ""),
                        json.dumps({k: it.get(k) for k in ("key", "label", "pending")}, default=str)[:300]
                        + (" | refused: " + why[it["key"]] if it["key"] in why else "")
                        + (" | last: " + json.dumps(last_logs(25), default=str)[-2500:] if it.get("pending") else ""))
                r = moderator(f"/games/{gid}/tm/resources/roll", f"winter roll {it.get('kind')}", json={"key": it["key"]})
                if r.status_code >= 300:
                    moderator(f"/games/{gid}/tm/resources/by-hand", f"winter item {it.get('kind')} by hand", json={"key": it["key"]})
                settle()
            rp = api("admin", "GET", f"/games/{gid}/tm/replacements")
            if rp.status_code == 200:
                info = rp.json()
                for f in info.get("pending") or []:
                    picks = {}
                    for pw, o in ((info.get("options") or {}).get(f) or {}).items():
                        sp = o.get("spaces") or []
                        picks[pw] = ({"space": rnd.choice(sp), "kind": rnd.choice(o.get("kinds") or [None])} if sp else {"space": "none"})
                    if f in seat:
                        act(f, "POST", f"/games/{gid}/tm/replacements", json={"faction": f, "picks": picks})
            for f in FACTIONS:
                if act(f, "POST", f"/games/{gid}/advance-turn").status_code < 300:
                    return
            moderator(f"/games/{gid}/advance-turn", "advance the turn")

        check_invariants("game start")
        for t in range(turns):
            where["turn"] = game().get("current_turn") or t + 1
            preludes()
            action_phase()
            winter()
            check_invariants(f"end of turn {where['turn']}" if (game().get("current_turn") or 1) > where["turn"]
                             else f"after the Winter of turn {where['turn']} (the turn did not advance)")
            g = game()
            try:
                from app.castle import tm_vp as TV
                gvv = g.get("game_variables") or {}
                comp = TV.compute(gvv, g.get("current_turn") or 1)
                rec = (gvv.get("tm_vp_record") or {}).get(str(where["turn"])) or {}
                store = ((gvv.get("tm_vp") or {}).get("store") or {})
                cur = {p["faction"]: p.get("current_vp") for p in g.get("players") or []}
                for pl, o in comp.items():
                    kinds = collections.Counter()
                    for x in store.get(pl) or []:
                        if isinstance(x, dict) and x.get("vp"):
                            kinds[x.get("type") or "?"] += x.get("vp") or 0
                    extra["vp"].append({"seed": seed, "turn": where["turn"], "player": pl, "record": rec.get(pl),
                                        "current": cur.get(pl), "base": o["base"], "items": o["items"],
                                        "corsairs": o["corsairs"], "nasrid": o["nasrid"], "roussillon": o["roussillon"],
                                        "cond": o["cond"], "total": o["total"], "n_spaces": len(o["spaces"]),
                                        "item_types": dict(kinds), "cond_list": [x.get("label") for x in o["cond_list"]]})
                extra["victory"] = gvv.get("tm_victory")
            except Exception as e:      # noqa: BLE001
                finding("CRASH", "the VP breakdown", f"{type(e).__name__}: {e}")
            log(f"  seed {seed}: turn {where['turn']} done -> turn {g.get('current_turn')}, {g.get('status')}, "
                f"{dict(stats)}")
            if g.get("status") != "active":
                break
    return dict(stats)


def report(findings: list, refused: collections.Counter, stats: list, args, extra: dict = None) -> str:
    out = ["# TM audit", "",
           f"{args.games} game(s) from seed {args.seed}, up to {args.turns} turn(s) each, at most {args.impulses} impulses a turn.", ""]
    tot = collections.Counter()
    for s in stats:
        tot.update(s)
    out.append("Played: " + ", ".join(f"{k} {v}" for k, v in sorted(tot.items())))
    out.append("")
    for kind in ("CRASH", "ILLEGAL", "INVARIANT", "WINDOW", "CARD", "SOFT", "NOTE", "MENU", "STUCK", "MODERATOR"):
        rows = collections.Counter((f["what"], f["detail"]) for f in findings if f["kind"] == kind)
        out.append(f"## {kind} ({sum(rows.values())})")
        out.append("")
        if not rows:
            out.append("None.")
        for (what, detail), n in rows.most_common():
            eg = next(f for f in findings if f["kind"] == kind and f["what"] == what and f["detail"] == detail)
            out.append(f"- x{n} **{what}** (seed {eg['seed']}, turn {eg['turn']}, {eg['phase']}): {detail}")
        out.append("")
    probes = (extra or {}).get("probes") or {}
    if probes:
        out += ["## PROBES (what the rules forbid, tried on purpose)", "",
                "| probe | tried | refused | accepted | refused for another reason |", "|---|---|---|---|---|"]
        for name, r in sorted(probes.items()):
            out.append(f"| {name} | {r['tried']} | {r['refused']} | {r['accepted']} | {r.get('other_reason', 0)} |")
        out.append("")
    vp = (extra or {}).get("vp") or []
    if vp:
        out += ["## VP at the end of each turn", "",
                "| seed | turn | player | record | spaces (VP) | markers | corsairs | Nasrid | Roussillon | conditional | total | where the markers come from |",
                "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for r in vp:
            out.append(f"| {r['seed']} | {r['turn']} | {r['player']} | {r['record']} | {r['n_spaces']} ({r['base']}) | {r['items']} | "
                       f"{r['corsairs']} | {r['nasrid']} | {r['roussillon']} | {r['cond']} | {r['total']} | "
                       + ", ".join(f"{k} {v}" for k, v in sorted(r['item_types'].items())) + " |")
        out.append("")
        for s, v in sorted(((extra or {}).get("victory") or {}).items()):
            out.append(f"- seed {s}: {json.dumps(v, default=str)}")
        out.append("")
    out.append(f"## REFUSED ({sum(refused.values())})")
    out.append("")
    for (route, why), n in refused.most_common(60):
        out.append(f"- x{n} `{route}`: {why}")
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="tm_audit")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--games", type=int, default=2)
    ap.add_argument("--turns", type=int, default=3)
    ap.add_argument("--impulses", type=int, default=40, help="impulses per Action Phase at most")
    ap.add_argument("--out", required=True)
    ap.add_argument("--one", type=int, default=None, help=argparse.SUPPRESS)
    ap.add_argument("--merge", nargs="*", default=None, help="the --one results of games run apart (in parallel): one report")
    a = ap.parse_args(argv)
    if a.one is not None:          # one game, in this process: its findings to a file
        findings, refused, extra = [], collections.Counter(), {}
        try:
            st = run_game(a.one, a.turns, a.impulses, findings, refused, lambda m: print(m, flush=True), extra)
        except Exception as e:      # noqa: BLE001 - the audit reports, it does not stop
            import traceback
            st = {}
            findings.append({"kind": "CRASH", "what": "the audit script itself", "detail": f"{type(e).__name__}: {e} "
                             + traceback.format_exc()[-400:], "seed": a.one, "turn": "?", "phase": "?"})
            print(traceback.format_exc(), flush=True)
        for f in findings:
            f.pop("key", None)
        json.dump({"findings": findings, "refused": [[list(k), n] for k, n in refused.items()], "stats": st,
                   "extra": extra},
                  open(a.out, "w", encoding="utf-8"))
        return 0
    import subprocess
    findings, refused, stats = [], collections.Counter(), []
    allx = {"vp": [], "victory": {}, "probes": {}}
    runs = ([(int(re.sub(r"\D", "", os.path.basename(x)) or 0), x) for x in a.merge] if a.merge is not None
            else [(s, None) for s in range(a.seed, a.seed + a.games)])
    if a.merge is not None:
        a.games = len(runs)
    for s, part in runs:
        if part is None:
            print(f"game seed {s}", flush=True)
            part = tempfile.mktemp(prefix=f"tm-audit-{s}-", suffix=".json")
            subprocess.run([sys.executable, "-m", "tests.tm_audit", "--one", str(s), "--turns", str(a.turns),
                            "--impulses", str(a.impulses), "--out", part], cwd=os.path.dirname(HERE), check=False)
        try:
            d = json.load(open(part, encoding="utf-8"))
        except (OSError, ValueError):
            findings.append({"kind": "CRASH", "what": "the audit script itself", "detail": "no result", "seed": s,
                             "turn": "?", "phase": "?"})
            continue
        findings += d["findings"]
        stats.append(d["stats"])
        ex = d.get("extra") or {}
        allx["vp"] += ex.get("vp") or []
        allx["victory"][s] = ex.get("victory")
        for name, r in (ex.get("probes") or {}).items():
            a_ = allx["probes"].setdefault(name, {"tried": 0, "refused": 0, "accepted": 0, "other_reason": 0})
            for k in a_:
                a_[k] += r.get(k, 0)
        for k, n in d["refused"]:
            refused[tuple(k)] += n
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(report(findings, refused, stats, a, allx))
    print(f"report: {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
