"""Make frozen replay cases from scripted plays (Phase 1, docs/CASTLE_FASE1_DISENO.md).

The safety net for separating the rules: each case is a recorded game that
must replay exactly; when a phase is rewritten, any change of behaviour shows
as a divergence. Real games are few on staging, so these plays are generated:
with a fixed seed, each step one player does something plausible (plays a card
for CP or as an event, discards, rolls dice, changes who holds a space on the
map, writes in the journal, passes), each game's own steps are taken (TM:
Espionage, Diplomacy and Spring are skipped through; IE: the National Goals at
the end of turns 1, 3 and 5), and the turns advance through the Winter, the
Victory checks and the deal.

    python -m tests.make_cases tm --seed 1 --turns 2 --out tests/replay_cases/tm_scripted_2turns.json

Refused requests (an action not allowed right now) are simply not part of the
game: only what the server accepted is recorded.
"""
import argparse
import os
import random
import sys
import tempfile


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="make_cases")
    ap.add_argument("code", choices=["tm", "ie", "pip", "vq"])
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--turns", type=int, default=2)
    ap.add_argument("--steps", type=int, default=40, help="actions per turn before everyone passes")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)

    url = f"sqlite:///{tempfile.mkdtemp(prefix='castle-script-')}/play.db"
    os.environ["DATABASE_URL"] = url
    os.environ.setdefault("SECRET_KEY", "castle-script-secret")
    os.environ.setdefault("ENVIRONMENT", "test")
    os.environ["CASTLE_COMMANDS"] = "record"
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

    from app.database import Base, SessionLocal, engine
    from app.main import app
    from fastapi.testclient import TestClient
    from tests.seeding import FACTIONS, game_players, seed_catalog, seed_users

    Base.metadata.create_all(bind=engine)
    rnd = random.Random(a.seed)
    # The game's own secret seeds follow the script's seed too, so the same
    # play gives the same dice on any version of the code (to compare two).
    import hashlib
    from app.castle import rng as _rng
    _n = {"i": 0}

    def _seed():
        _n["i"] += 1
        return hashlib.sha256(f"make_cases/{a.code}/{a.seed}/{_n['i']}".encode()).digest()
    _rng.new_seed = _seed
    with TestClient(app) as client:
        db = SessionLocal()
        try:
            seed_catalog(db)
            if a.code == "tm" and os.environ.get("MAKE_CASES_TM_MIX"):
                # resources to pay ransoms and draw as benefits, and Espionage (TM-074)
                from app.castle import models as _cm
                for k in range(14):
                    db.add(_cm.CastleCard(game_type_code="tm", card_natural_id=f"TM-{600 + k}", name=f"naval {k}",
                                          card_type="resource", deck_type="naval", ops_value=1 + k % 3))
                for k in range(8):
                    db.add(_cm.CastleCard(game_type_code="tm", card_natural_id=f"TM-{650 + k}", name=f"caravan {k}",
                                          card_type="resource", deck_type="caravan", ops_value=1 + k % 2))
                db.add(_cm.CastleCard(game_type_code="tm", card_natural_id="TM-074", name="Espionage",
                                      card_type="event", deck_type="main", ops_value=2))
                db.commit()
            users = seed_users(db)
        finally:
            db.close()

        def api(who, method, path, **kw):
            h = {"Authorization": f"Bearer {users[who]['token']}"}
            return client.request(method, f"/api/castle{path}", headers=h, **kw)

        seat = {f: f"p{i + 1}" for i, f in enumerate(FACTIONS[a.code])}
        r = api("admin", "POST", "/games", json={"game_type_code": a.code, "name": f"scripted {a.code} {a.seed}",
                                                 "players": game_players(a.code, users)})
        r.raise_for_status()
        gid = r.json()["id"]
        accepted = {"n": 0}
        refused: dict = {}

        def act(f, method, path, **kw):
            p = kw.pop("params", {}) or {}
            p.setdefault("faction", f)
            res = api(seat.get(f, "admin"), method, path, params=p, **kw)
            if res.status_code < 300:
                accepted["n"] += 1
            else:
                try:
                    why = str(res.json().get("detail"))[:90]
                except Exception:      # noqa: BLE001
                    why = res.text[:90]
                k = f"{method} {path.split('/games/')[-1].split('/', 1)[-1]} -> {res.status_code} {why}"
                refused[k] = refused.get(k, 0) + 1
            return res

        def game():
            return api("admin", "GET", f"/games/{gid}").json()

        def hand(f):
            res = api(seat[f], "GET", f"/games/{gid}/hand", params={"faction": f})
            return [c for c in (res.json() if res.status_code == 200 else []) if c.get("state") == "in_hand"]

        def board_edit(f):
            g = game()
            gv = g.get("game_variables") or {}
            if a.code == "tm" and rnd.random() < 0.25:
                # a capture: a rival's leader goes to this player's dungeon
                ms = gv.get("tm_markers")
                if isinstance(ms, list):
                    from app.castle.deck_engine import _tm_board_def
                    from app.castle.tm_diplomacy import player_of
                    leaders = _tm_board_def()["leaders"]
                    rivals = [i for i, m in enumerate(ms) if m.get("kind") == "leader"
                              and not str(m.get("space") or "").startswith("dungeon.")
                              and player_of((leaders.get(m.get("id")) or {}).get("power") or "") not in (None, f)]
                    if rivals:
                        new = [dict(m) for m in ms]
                        new[rnd.choice(rivals)]["space"] = f"dungeon.{f}"
                        act(f, "PATCH", f"/games/{gid}/variables",
                            json={"game_variables": {"tm_markers": new}, "base": {"tm_markers": ms}})
                        return
            key, where = {"tm": ("tm_markers", "space"), "pip": ("pip_markers", "city"),
                          "ie": ("ie_markers", "space")}.get(a.code, (None, None))
            ms = gv.get(key) if key else None
            if not isinstance(ms, list) or not ms:
                return
            places = sorted({m.get(where) for m in ms if m.get(where) and m.get("kind") == "control"} or
                            {m.get(where) for m in ms if m.get(where)})
            if not places:
                return
            place = rnd.choice(places)
            new = [m for m in ms if not (m.get(where) == place and m.get("kind") == "control")]
            if a.code == "ie":
                new.append({"kind": "piece", "type": f"{f}_infl", "space": place, "face": 1})
            elif a.code == "tm":
                power = {"muslim": "north_africa"}.get(f, f)
                new.append({"kind": "control", "space": place, "power": power, "shape": "square"})
            else:
                new.append({"city": place, "kind": "control", "power": f, "shape": "square"})
            act(f, "PATCH", f"/games/{gid}/variables", json={"game_variables": {key: new}, "base": {key: ms}})

        def diplomacy():
            """The Diplomacy panel's round (every game): in impulse order, each
            power answers what it was offered, may offer something to a power
            after it, and ends its round."""
            for _ in range(30):
                d = api("admin", "GET", f"/games/{gid}/diplomacy")
                if d.status_code != 200 or d.json().get("status") != "active":
                    return
                d = d.json()
                cur = d.get("current_proposer_faction")
                if not cur:
                    return
                order = d.get("factions_order") or []
                for pr in d.get("proposals") or []:
                    if pr.get("to_faction") == cur and pr.get("status") == "pending":
                        act(cur, "POST", f"/games/{gid}/diplomacy/proposals/{pr['id']}/respond",
                            json={"accept": rnd.random() < 0.5})
                later = order[order.index(cur) + 1:] if cur in order else []
                if later and rnd.random() < 0.5:
                    act(cur, "POST", f"/games/{gid}/diplomacy/propose",
                        json={"from_faction": cur, "to_faction": rnd.choice(later), "text": f"offer {rnd.randint(1, 99)}"})
                act(cur, "POST", f"/games/{gid}/diplomacy/end-round")

        def pip_turn1():
            """PIP's Turn 1 opening: Civitate (the Pope safe), the two limited
            negotiations, the Macedonian Dynasty and its gift."""
            if a.code != "pip":
                return
            for _ in range(12):
                t1 = (game().get("game_variables") or {}).get("pip_turn1") or {}
                step = t1.get("step")
                if not step or step == "done":
                    return
                if step == "civitate":
                    act("moderator", "POST", f"/games/{gid}/pip/turn1/civitate", json={"outcome": rnd.choice(["A", "B", "C"])})
                    continue
                moved = False
                for key in ("diplo1", "diplo2"):
                    dp = t1.get(key) or {}
                    ann, rec = dp.get("announcer"), dp.get("recipient")
                    if not ann or dp.get("closed"):
                        continue
                    if not dp.get("items"):
                        act(ann, "POST", f"/games/{gid}/pip/turn1/announce", json={"faction": ann, "text": "peace this turn"})
                    for it in ((game().get("game_variables") or {}).get("pip_turn1") or {}).get(key, {}).get("items") or []:
                        if it.get("status") == "pending" and rec:
                            act(rec, "POST", f"/games/{gid}/pip/turn1/respond",
                                json={"faction": rec, "item_id": it["id"], "accept": rnd.random() < 0.6})
                    act(ann, "POST", f"/games/{gid}/pip/turn1/close-diplo", json={"faction": ann})
                    moved = True
                    break
                if moved:
                    continue
                mac = t1.get("macedonian") or {}
                if mac.get("tie"):
                    act("moderator", "POST", f"/games/{gid}/pip/turn1/macedonian/tiebreak", json={"winner": mac["tie"][0]})
                    continue
                if mac.get("phase") == "gift" or mac.get("winner"):
                    w = "byzantium"          # Byzantium gives the winner a card
                    op = api(seat.get(w, "admin"), "GET", f"/games/{gid}/pip/turn1/gift-options", params={"faction": w})
                    opts = op.json() if op.status_code == 200 else []
                    if isinstance(opts, dict):
                        opts = opts.get("cards") or opts.get("options") or []
                    cands = [c for c in opts if isinstance(c, dict)]
                    if cands:
                        cid = cands[0].get("instance_id") or cands[0].get("id")
                        act(w, "POST", f"/games/{gid}/pip/turn1/macedonian/gift", json={"card_instance_id": cid})
                    else:
                        act("moderator", "POST", f"/games/{gid}/pip/turn1/macedonian/gift", json={})
                    continue
                for f in ("seljuk", "hre", "normandy"):
                    if not (mac.get("committed") or {}).get(f):
                        cards = [c for c in hand(f) if not c.get("card", {}).get("is_home_card")]
                        if cards:
                            act(f, "POST", f"/games/{gid}/pip/turn1/macedonian/commit",
                                json={"faction": f, "card_instance_id": cards[0]["id"]})

        def edicts():
            """PIP's Edicts: everyone submits a card, then they resolve in order."""
            if a.code != "pip":
                return
            for _ in range(20):
                e = api("admin", "GET", f"/games/{gid}/pip/edicts")
                if e.status_code != 200:
                    return
                e = e.json()
                if e.get("status") == "pending":
                    for sub in e.get("submissions") or []:
                        f = sub.get("faction")
                        if f and not sub.get("has_submitted"):
                            cards = [c for c in hand(f) if not c.get("card", {}).get("is_home_card")] or hand(f)
                            if cards:
                                act(f, "POST", f"/games/{gid}/pip/edicts/submit", json={"card_instance_id": cards[0]["id"]})
                    continue
                if e.get("status") == "revealed" and e.get("current_faction"):
                    f = e["current_faction"]
                    if act(f, "POST", f"/games/{gid}/pip/edicts/play-current", json={"notes": "scripted"}).status_code >= 300:
                        act(f, "POST", f"/games/{gid}/pip/edicts/discard-current", json={})
                    continue
                return

        def tm_view(f=None):
            r = api(seat.get(f, "admin"), "GET", f"/games/{gid}/tm/diplomacy", params={"faction": f} if f else {})
            return r.json() if r.status_code == 200 and isinstance(r.json(), dict) else None

        # MAKE_CASES_TM_MIX=1 opens the branches the default play leaves out
        # (a captor's release, a ransom paid with a resource, every captive
        # rolled for, Espionage used): for comparing two versions of the code.
        # Off by default, so the frozen cases stay as they were made.
        MIX = bool(os.environ.get("MAKE_CASES_TM_MIX"))

        def tm_ransom_and_war():
            """TM 9.3 and 9.4, played: ransoms answered and benefits taken, then
            each player declares (or not) in turn; joins and interventions answered."""
            for _ in range(60):
                v = tm_view()
                if not v or v.get("stage") in (None, "done"):
                    return
                if v["stage"] == "ransom":
                    moved = False
                    for c in v.get("captives") or []:
                        if c.get("status") == "open" and c.get("owner"):
                            o = c["owner"]
                            mine = next((x for x in (tm_view(o) or {}).get("captives") or [] if x.get("id") == c["id"]), {})
                            cards = (tm_view(o) or {}).get("ransom_cards") or []
                            keys = mine.get("keys") or []
                            if MIX and c.get("captor") in seat and rnd.random() < 0.25:
                                r = act(c["captor"], "POST", f"/games/{gid}/tm/diplomacy/ransom",
                                        json={"leader": c["id"], "action": "release"})
                                moved = moved or r.status_code < 300
                                continue
                            if MIX and keys and (tm_view(o) or {}).get("has_resource") and rnd.random() < 0.5:
                                r = act(o, "POST", f"/games/{gid}/tm/diplomacy/ransom",
                                        json={"leader": c["id"], "action": "pay", "pay": "resource",
                                              "key": rnd.choice(keys)["id"]})
                            elif cards and keys and rnd.random() < 0.6:
                                r = act(o, "POST", f"/games/{gid}/tm/diplomacy/ransom",
                                        json={"leader": c["id"], "action": "pay", "pay": "card",
                                              "card_id": rnd.choice(cards)["id"], "key": rnd.choice(keys)["id"]})
                            else:
                                r = act(o, "POST", f"/games/{gid}/tm/diplomacy/ransom", json={"leader": c["id"], "action": "keep"})
                            moved = moved or r.status_code < 300
                    if not moved:
                        for c in v.get("captives") or []:
                            cap = c.get("captor")
                            if c.get("status") != "kept" or cap not in seat:
                                continue
                            if c.get("roll") is None:
                                act(cap, "POST", f"/games/{gid}/tm/diplomacy/benefit",
                                    json={"leader": c["id"], "action": "roll" if MIX else rnd.choice(["roll", "roll", "skip"])})
                                moved = True
                            elif isinstance(c.get("roll"), dict) and c["roll"].get("ok") and not c["roll"].get("choice"):
                                mine = next((x for x in (tm_view(cap) or {}).get("captives") or [] if x.get("id") == c["id"]), {})
                                opts = mine.get("unrest_options") or []
                                if opts and rnd.random() < (0.2 if MIX else 0.5):
                                    act(cap, "POST", f"/games/{gid}/tm/diplomacy/benefit",
                                        json={"leader": c["id"], "action": "unrest", "spaces": [o["id"] for o in opts[:2]]})
                                else:
                                    act(cap, "POST", f"/games/{gid}/tm/diplomacy/benefit", json={"leader": c["id"], "action": "resource"})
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
                        act(winner, "POST", f"/games/{gid}/tm/diplomacy/intervene", json={"yes": rnd.random() < 0.5})
                        continue
                    return
                if step == "declare" and cur in seat:
                    mv = tm_view(cur) or {}
                    ww = mv.get("war") or {}
                    opts = [o for o in ww.get("options") or [] if not o.get("why_not") and o.get("cost") is not None]
                    cards = ww.get("pay_cards") or []
                    body = {"decls": [], "pay_ids": []}
                    if ww.get("espionage"):
                        opp = ww["espionage"].get("opponents") or []
                        body["espionage"] = ({"use": True, "target": rnd.choice(opp)} if MIX and opp and rnd.random() < 0.5
                                             else {"use": False})
                    if opts and rnd.random() < 0.5:
                        o = rnd.choice(opts)
                        need, paid = int(o["cost"] or 0), []
                        for c in sorted(cards, key=lambda c: -(c.get("cp") or 0)):
                            if sum(x.get("cp") or 0 for x in paid) >= need:
                                break
                            paid.append(c)
                        if sum(x.get("cp") or 0 for x in paid) >= need:
                            body = dict(body, decls=[{"by": o["by"], "target": o["target"]}], pay_ids=[c["id"] for c in paid])
                    r = act(cur, "POST", f"/games/{gid}/tm/diplomacy/declare", json=body)
                    if r.status_code >= 300 and body["decls"]:
                        act(cur, "POST", f"/games/{gid}/tm/diplomacy/declare",
                            json={k: v for k, v in body.items() if k not in ("decls", "pay_ids")} | {"decls": [], "pay_ids": []})
                    continue
                return

        def preludes():
            pip_turn1()
            diplomacy()
            edicts()
            if a.code != "tm":
                return
            for f in FACTIONS["tm"]:
                act(f, "POST", f"/games/{gid}/tm/espionage/t1-ready", json={})
            tm_ransom_and_war()
            for path in ("tm/diplomacy/skip", "tm/spring/skip"):      # the moderator's to skip what is left
                act("moderator", "POST", f"/games/{gid}/{path}", json={})

        def national_goals():
            if a.code != "ie":
                return
            for f in FACTIONS["ie"]:
                r = act(f, "POST", f"/games/{gid}/ie/ng/draw")
                if r.status_code < 300 and isinstance(r.json(), list) and r.json():
                    act(f, "POST", f"/games/{gid}/ie/ng/select", json={"keep_instance_id": r.json()[0]["id"]})

        for turn in range(a.turns):
            preludes()
            passed = set()
            for _ in range(a.steps):
                live = [f for f in FACTIONS[a.code] if f not in passed]
                if not live:
                    break
                f = rnd.choice(live)
                cards = hand(f)
                roll = rnd.random()
                if not cards or roll < 0.08:
                    act(f, "POST", f"/games/{gid}/end-turn")
                    passed.add(f)
                elif roll < 0.50:
                    c = rnd.choice(cards)
                    act(f, "POST", f"/games/{gid}/cards/{c['id']}/play",
                        json={"play_type": "event" if rnd.random() < 0.3 else "ops", "notes": "scripted"})
                elif roll < 0.62:
                    c = rnd.choice(cards)
                    act(f, "POST", f"/games/{gid}/cards/{c['id']}/discard-hand")
                elif roll < 0.72:
                    act(f, "POST", f"/games/{gid}/dice", json={"sides": 6, "count": rnd.randint(1, 4), "comment": "scripted"})
                elif roll < 0.90:
                    board_edit(f)
                else:
                    act(f, "POST", f"/games/{gid}/message", json={"message": f"step {rnd.randint(1, 999)}", "faction": f})
            def pass_all():
                import re
                for f in FACTIONS[a.code]:
                    for _ in range(4):
                        r = act(f, "POST", f"/games/{gid}/end-turn")
                        if r.status_code < 300 or "already passed" in r.text:
                            break
                        m = re.search(r"Must play before passing: ([^\"]+?)\"", r.text)
                        if m:   # cards that must be played first: a home card, or down to the admin limit
                            def play(c):
                                if act(f, "POST", f"/games/{gid}/cards/{c['id']}/play", json={"play_type": "ops", "notes": "scripted"}).status_code >= 300:
                                    act(f, "POST", f"/games/{gid}/cards/{c['id']}/play", json={"play_type": "event", "notes": "scripted"})
                            for part in [x.strip() for x in m.group(1).split(",")]:
                                lim = re.match(r"admin limit: play down to (\d+) card", part)
                                if lim:
                                    rest = [c for c in hand(f) if not c.get("card", {}).get("is_home_card")]
                                    for c in rest[:max(0, len(hand(f)) - int(lim.group(1)))]:
                                        play(c)
                                    continue
                                for c in hand(f):
                                    if c.get("card", {}).get("name") == part:
                                        play(c)
                            continue
                        m = re.search(r"Play (\d+) more before passing", r.text)
                        if m:   # PIP: over the admin limit, play down to it
                            others = [c for c in hand(f) if not c.get("card", {}).get("is_home_card")]
                            for c in others[:int(m.group(1))]:
                                if act(f, "POST", f"/games/{gid}/cards/{c['id']}/play", json={"play_type": "ops", "notes": "scripted"}).status_code >= 300:
                                    act(f, "POST", f"/games/{gid}/cards/{c['id']}/play", json={"play_type": "event", "notes": "scripted"})
                            continue
                        m = re.search(r"Discard (\d+) before passing", r.text)
                        if m:   # over the admin limit: discard down to it
                            others = [c for c in hand(f) if not c.get("card", {}).get("is_home_card")]
                            for c in others[:int(m.group(1))]:
                                act(f, "POST", f"/games/{gid}/cards/{c['id']}/discard-hand")
                            continue
                        break
            pass_all()
            national_goals()
            pass_all()
            if a.code == "tm":
                act("moderator", "POST", f"/games/{gid}/tm/apply-forced-events")
                # the Winter rolls (18.3, 18.5, 18.8): rolled by the server; one that needs
                # a choice at the table is marked done by hand
                for _ in range(3):
                    rs = api("admin", "GET", f"/games/{gid}/tm/resources")
                    todo = [it for it in (rs.json().get("items") if rs.status_code == 200 else []) if not it.get("done")]
                    if not todo:
                        break
                    for it in todo:
                        r = act("moderator", "POST", f"/games/{gid}/tm/resources/roll", json={"key": it["key"]})
                        if r.status_code >= 300:
                            act("moderator", "POST", f"/games/{gid}/tm/resources/by-hand", json={"key": it["key"]})
                rp = api("admin", "GET", f"/games/{gid}/tm/replacements")
                if rp.status_code == 200:
                    info = rp.json()
                    for f in info.get("pending") or []:
                        picks = {}
                        for pw, o in ((info.get("options") or {}).get(f) or {}).items():
                            sp = o.get("spaces") or []
                            picks[pw] = ({"space": rnd.choice(sp), "kind": rnd.choice(o.get("kinds") or [None])}
                                         if sp and rnd.random() < 0.8 else {"space": "none"})
                        act(f, "POST", f"/games/{gid}/tm/replacements", json={"faction": f, "picks": picks})
            act("moderator", "POST", f"/games/{gid}/advance-turn")
            g = game()
            print(f"turn {turn + 1} done: now turn {g.get('current_turn')}, status {g.get('status')}, "
                  f"{accepted['n']} accepted requests so far", flush=True)
            if g.get("status") != "active":
                break
        if os.environ.get("MAKE_CASES_DEBUG"):
            for k, n in sorted(refused.items(), key=lambda x: -x[1])[:25]:
                print(f"  refused x{n}: {k}")

    if os.environ.get("MAKE_CASES_JOURNAL"):        # the journal, for comparing two versions of the code
        import json
        from app.castle import models as cm
        db = SessionLocal()
        try:
            rows = db.query(cm.CastleActionLog).filter_by(game_id=gid).order_by(cm.CastleActionLog.sequence_number).all()
            with open(os.environ["MAKE_CASES_JOURNAL"], "w", encoding="utf-8") as f:
                json.dump([{"seq": r.sequence_number, "type": r.action_type, "data": r.action_data,
                            "user": r.user_name, "turn": r.turn_number} for r in rows], f, ensure_ascii=False, indent=0, default=str)
        finally:
            db.close()
    from app.castle.replay import export_case, load_case
    case = load_case(url, gid)
    return export_case(case, a.out, allow_unrevealed=True)


if __name__ == "__main__":
    sys.exit(main())
