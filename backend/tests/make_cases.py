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
    ap.add_argument("--tm-full", action="store_true",
                    help="TM: play the Headlines and the Spring (Naval Escort, Troop Deployment) instead of skipping them")
    ap.add_argument("--ie-seq", action="store_true",
                    help="IE: the sequence of play in \"enforce\", played in impulse order by the audit bot (tests/ie_audit.py)")
    ap.add_argument("--ie-case", choices=["war", "naval", "italy", "crisis", "gw"],
                    help="IE, with --ie-seq: the phase this case is for (design 9.4): wars declared and played, a naval "
                         "battle fought, the Italy card played, a crisis rolled, a Great War turn")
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
                db.add(_cm.CastleCard(game_type_code="tm", card_natural_id="TM-097", name="War Preparations",
                                      card_type="event", deck_type="main", ops_value=2))
                db.commit()
            if a.code == "ie" and a.ie_case == "italy":
                # the Italy card (IE-030, mandatory: 22.1), as the real catalogue has it
                from app.castle import models as _cm
                db.add(_cm.CastleCard(game_type_code="ie", card_natural_id="IE-030", name="Italy", card_type="mandatory",
                                      deck_type="main", ops_value=2, available_from_turn=1,
                                      after_event_action="discard", mandatory_event=True))
                db.commit()
            if a.code == "pip" and os.environ.get("MAKE_CASES_PIP_MIX"):
                # the two cancel cards of the Edicts: Holy Prayer, then Witchcraft
                from app.castle import models as _cm
                for nid, name in (("PIP-010", "Holy Prayer"), ("PIP-024", "Witchcraft")):
                    db.add(_cm.CastleCard(game_type_code="pip", card_natural_id=nid, name=name,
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
        if a.code == "tm" and os.environ.get("MAKE_CASES_TM_MIX"):
            # some Ocean Zones explored, so the Naval Escort has somewhere to go
            gv0 = api("admin", "GET", f"/games/{gid}").json().get("game_variables") or {}
            ms0 = gv0.get("tm_markers")
            if isinstance(ms0, list):
                for pw, oz in (("north_africa", "ocean_5"), ("portugal", "ocean_1"), ("portugal", "ocean_2"),
                               ("spain", "ocean_3"), ("france", "ocean_4")):
                    ms0.append({"kind": "control", "space": oz, "power": pw, "shape": "hex"})
                api("admin", "PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_markers": ms0}})
        refused: dict = {}

        def act(f, method, path, **kw):
            p = kw.pop("params", {}) or {}
            p.setdefault("faction", f)
            res = api(seat.get(f, "admin"), method, path, params=p, **kw)
            if res.status_code < 300:
                accepted["n"] += 1
                if a.code == "tm" and (game().get("game_variables") or {}).get("castle_end_pending"):
                    # an automatic victory the script stumbled into: its moderator reverts it and
                    # the game goes on (it would wait for the moderator otherwise: castle/game_end.py)
                    api("admin", "POST", f"/games/{gid}/tm/victory/revert", params={"faction": "moderator"})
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
                        act("moderator", "PATCH", f"/games/{gid}/variables",      # step 3: a correction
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
            act("moderator" if a.code == "tm" else f, "PATCH", f"/games/{gid}/variables",   # TM step 3: the moderator's
                json={"game_variables": {key: new}, "base": {key: ms}})

        def a_tm_ready():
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
                if a_tm_ready():
                    continue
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

        PIP_MIX = a.code == "pip" and bool(os.environ.get("MAKE_CASES_PIP_MIX"))

        def edicts():
            """PIP's Edicts: everyone submits a card, then they resolve in order.
            With MAKE_CASES_PIP_MIX=1 the cancel cards come into play too."""
            if a.code != "pip":
                return
            if PIP_MIX:
                for nid in ("PIP-010", "PIP-024"):
                    if rnd.random() < 0.7:
                        card_to_hand(nid)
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
                            if PIP_MIX:
                                cancel = [c for c in cards if c.get("card", {}).get("card_natural_id") in ("PIP-010", "PIP-024")]
                                if cancel and rnd.random() < 0.8:
                                    cards = cancel
                            if cards:
                                act(f, "POST", f"/games/{gid}/pip/edicts/submit", json={"card_instance_id": cards[0]["id"]})
                    continue
                if e.get("status") == "revealed" and e.get("current_faction") and e.get("current_kind") == "cancel":
                    f = e["current_faction"]
                    me = next((x for x in e["submissions"] if x.get("order_index") == e.get("current_index")), {})
                    body = {"restore": False}
                    if me.get("card_natural_id") == "PIP-024" and (e.get("extra_state") or {}).get("holy_prayer_target") \
                            and rnd.random() < 0.5:
                        body = {"restore": True}
                    else:
                        opts = [x["id"] for x in e["submissions"] if x.get("id") and x["id"] != me.get("id")
                                and not x.get("cancelled") and not x.get("played")]
                        body["target_submission_id"] = rnd.choice(opts) if opts else None
                    act(f, "POST", f"/games/{gid}/pip/edicts/cancel", json=body)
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

        def tm_headlines():
            """TM Headlines (Spring, 10): each player commits a headline and a
            support card; then, rank by rank, the headline is played; rank 2
            may take the admin tradeoff; rank 4 picks a minor power."""
            for k in range(30):
                r = api("admin", "GET", f"/games/{gid}/tm/headlines")
                if r.status_code != 200:
                    return
                ph = r.json()
                if ph["status"] == "pending" and k == 0 and MIX:
                    # Espionage (TM-074): its holder may play it before the reveal
                    for f in FACTIONS["tm"]:
                        ev = api(seat[f], "GET", f"/games/{gid}/tm/espionage", params={"faction": f}).json() or {}
                        opp = (ev.get("can_play") or {}).get("opponents") or []
                        if opp and rnd.random() < 0.7:
                            act(f, "POST", f"/games/{gid}/tm/espionage/play", json={"target": rnd.choice(opp)})
                            tm_espionage_pick()
                    ph = api("admin", "GET", f"/games/{gid}/tm/headlines").json()
                if ph["status"] == "pending":
                    moved = False
                    for sub in ph["submissions"]:
                        f = sub.get("faction")
                        if sub.get("has_submitted") or f not in seat:
                            continue
                        main = [c for c in hand(f) if c.get("deck_type", "main") == "main"]
                        cs = [c for c in main if not c.get("card", {}).get("is_home_card")]
                        if len(cs) < 2:
                            cs = main          # Home cards are valid in both slots: a player always has two
                        if len(cs) < 2:
                            continue
                        for _try in range(4 if MIX else 1):
                            h, sp = rnd.sample(cs, 2)
                            if act(f, "POST", f"/games/{gid}/tm/headlines/submit",
                                   json={"headline_card_instance_id": h["id"],
                                         "support_card_instance_id": sp["id"]}).status_code < 300:
                                moved = True
                                break
                    if not moved:
                        return
                    continue
                if ph["status"] != "revealed":
                    return
                es = ph.get("extra_state") or {}
                q = (game().get("game_variables") or {}).get("tm_event") or {}
                if (q.get("asks") or q.get("player")) in seat and (q.get("form") or {}).get("fields"):
                    # a question left open (a leader given back: his owner says where, 9.1): the first options of each
                    act(q.get("asks") or q["player"], "POST", f"/games/{gid}/tm/event", json={"action": "answer", "answers": {
                        x["key"]: [o["value"] for o in x.get("options") or []][:x.get("min") or 1] for x in q["form"]["fields"]}})
                w = es.get("waiting")
                given = [e for e in ((game().get("game_variables") or {}).get("tm_impulse") or {}).get("log") or []
                         if e.get("kind") == "granted" and not e.get("done")]
                if w in seat and given:           # the CP this headline gives another player: he ends them first
                    if act(given[-1]["player"], "POST", f"/games/{gid}/tm/impulse/done").status_code >= 300:
                        return
                    continue
                if w in seat:
                    # 10: the headline is an impulse: one action of its CP through the server, then it ends
                    m = act(w, "GET", f"/games/{gid}/tm/actions")
                    if m.status_code < 300:
                        left = ((m.json().get("budget") or {}).get("left")) or 0
                        doable = [(x["key"], o["value"]) for x in m.json().get("actions") or [] if x.get("choices")
                                  and not x.get("why_not") for o in x["choices"] if o.get("cp") is not None and o["cp"] <= left]
                        if doable:
                            k, v = doable[rnd.randrange(len(doable))]
                            act(w, "POST", f"/games/{gid}/tm/actions", json={"action": k, "choice": v})
                    act(w, "POST", f"/games/{gid}/tm/headlines/end-impulse")
                    continue
                f = ph.get("current_rank_faction")
                if f not in seat:
                    return
                es = ph.get("extra_state") or {}
                if es.get("rank2_outcome") == "admin_tradeoff" and not es.get("rank2_admin_tradeoff"):
                    r2 = next((x.get("faction") for x in ph["submissions"] if x.get("rank") == 2), None)
                    if r2 in seat and act(r2, "POST", f"/games/{gid}/tm/headlines/admin-tradeoff",
                                          json={"accept": rnd.random() < 0.5}).status_code < 300:
                        continue
                if ph["current_rank"] == 4:
                    mp = ph.get("minor_powers") or []
                    # a marker that cannot move is refused: he tries another Minor Power, or lets it be
                    if not any(act(f, "POST", f"/games/{gid}/tm/headlines/pick-minor-power",
                                   json=body).status_code < 300
                               for body in [{"minor_power": m} for m in rnd.sample(mp, len(mp))] + [{"skip": True}]):
                        return
                    continue
                if act(f, "POST", f"/games/{gid}/tm/headlines/play-current", json={"notes": "scripted"}).status_code >= 300:
                    return

        def drop(f, c):
            """A card out of the hand: in TM no player discards by himself (26 Dec 2026), its moderator does."""
            if a.code == "tm":
                return act("moderator", "POST", f"/games/{gid}/admin/move-card", json={"instance_id": c["id"], "target_state": "discarded"})
            return act(f, "POST", f"/games/{gid}/cards/{c['id']}/discard-hand")

        def card_to_hand(nid):
            """The moderator puts this card (by natural id) in a random player's hand."""
            from app.castle import models as _cm
            _db = SessionLocal()
            try:
                row = (_db.query(_cm.CastleGameCardInstance).join(_cm.CastleCard)
                       .filter(_cm.CastleGameCardInstance.game_id == gid,
                               _cm.CastleCard.card_natural_id == nid).first())
                iid = row.id if row else None
            finally:
                _db.close()
            if iid:
                act("moderator", "POST", f"/games/{gid}/admin/move-card",
                    json={"instance_id": iid, "target_state": "in_hand", "target_faction": rnd.choice(FACTIONS[a.code])})

        def tm_espionage_pick():
            """Espionage played: the holder takes a card from the target's hand."""
            for _ in range(3):
                v = api("admin", "GET", f"/games/{gid}/tm/espionage").json() or {}
                pub = v.get("public") or {}
                by = pub.get("by")
                if pub.get("stage") != "pick" or by not in seat:
                    return
                mine = api(seat[by], "GET", f"/games/{gid}/tm/espionage", params={"faction": by}).json() or {}
                cards = [c for c in mine.get("hand") or [] if not c.get("home")]
                act(by, "POST", f"/games/{gid}/tm/espionage/pick",
                    json={"card_id": rnd.choice(cards)["id"] if cards else None})

        def tm_spring():
            """TM Spring (10): Naval Escort, then Troop Deployment, one player
            after another; War Preparations when held."""
            for _ in range(40):
                v = api("admin", "GET", f"/games/{gid}/tm/spring").json() or {}
                cur, stage = v.get("current"), v.get("stage")
                if stage not in ("naval", "troops") or cur not in seat:
                    return
                mine = api(seat[cur], "GET", f"/games/{gid}/tm/spring", params={"faction": cur}).json() or {}
                if stage == "naval":
                    o = mine.get("naval") or {}
                    out, back, oceans, ports = (o.get(k) or [] for k in ("out", "back", "oceans", "ports"))
                    body = {"frm": None, "to": None}
                    roll = rnd.random()
                    if out and oceans and roll < 0.6:
                        body = {"frm": rnd.choice(out)["id"], "to": rnd.choice(oceans)["id"]}
                    elif back and ports and roll < 0.8:
                        body = {"frm": rnd.choice(back)["id"], "to": rnd.choice(ports)["id"]}
                    if act(cur, "POST", f"/games/{gid}/tm/spring/naval", json=body).status_code >= 300 and body["frm"]:
                        act(cur, "POST", f"/games/{gid}/tm/spring/naval", json={"frm": None, "to": None})
                    continue
                wp = mine.get("war_prep")
                if wp and wp.get("keys") and wp.get("powers") and rnd.random() < 0.7:
                    if act(cur, "POST", f"/games/{gid}/tm/spring/deploy",
                           json={"war_prep": True, "power": rnd.choice(wp["powers"])["id"],
                                 "wp_key": rnd.choice(wp["keys"])["id"]}).status_code < 300:
                        continue
                plans = []
                for row in mine.get("troops") or []:
                    keys = [k for k in row.get("keys") or [] if k.get("dests") and k.get("classes")]
                    if not keys or rnd.random() < 0.2:
                        plans.append({"power": row["power"], "skip": True})
                        continue
                    k = rnd.choice(keys)
                    leaders = [l["id"] for l in (k.get("leaders") or [])][:rnd.randint(0, 2)]
                    units = {}
                    for c in rnd.sample(k["classes"], min(len(k["classes"]), rnd.randint(1, 2))):
                        if c.get("needs_multi") and not leaders:
                            continue
                        units[c["cls"]] = rnd.choice(c["options"][:3])
                    dests = [x["id"] for x in k["dests"] if x["id"] in (k.get("land_only") or [])] if rnd.random() < 0.7 else []
                    plans.append({"power": row["power"], "origin": k["id"], "units": units, "leaders": leaders,
                                  "dest": rnd.choice(dests or [x["id"] for x in k["dests"]])})
                r = act(cur, "POST", f"/games/{gid}/tm/spring/deploy", json={"plans": plans})
                if r.status_code >= 300:
                    # too many for the leaders, or no way through: one unit, no leader, or none at all
                    small = [dict(p, units={next(iter(p["units"])): 1} if p.get("units") else {}, leaders=[])
                             if not p.get("skip") and p.get("units") else {"power": p["power"], "skip": True} for p in plans]
                    if act(cur, "POST", f"/games/{gid}/tm/spring/deploy", json={"plans": small}).status_code >= 300:
                        act(cur, "POST", f"/games/{gid}/tm/spring/deploy",
                            json={"plans": [{"power": p["power"], "skip": True} for p in plans]})

        def preludes():
            pip_turn1()
            diplomacy()
            edicts()
            if a.code != "tm":
                return
            if a.tm_full and MIX and rnd.random() < 0.6:
                card_to_hand("TM-074")       # Espionage, played in the Headline Phase
            tm_ransom_and_war()
            if a.tm_full:
                if (tm_view() or {}).get("stage") not in (None, "done"):
                    act("moderator", "POST", f"/games/{gid}/tm/diplomacy/skip", json={})
                tm_headlines()
                if MIX and rnd.random() < 0.6:
                    card_to_hand("TM-097")   # War Preparations in someone's hand for the Deployment
                tm_spring()
            # the moderator's to skip what is left; no impulse card before the Headlines are over
            for path in ("tm/diplomacy/skip", "tm/headlines/skip", "tm/spring/skip"):
                act("moderator", "POST", f"/games/{gid}/{path}", json={})

        def national_goals():
            if a.code != "ie":
                return
            for f in FACTIONS["ie"]:
                r = act(f, "POST", f"/games/{gid}/ie/ng/draw")
                if r.status_code < 300 and isinstance(r.json(), list) and r.json():
                    act(f, "POST", f"/games/{gid}/ie/ng/select", json={"keep_instance_id": r.json()[0]["id"]})

        def tm_turn_of():
            """TM, 11.0 enforced: whose impulse it is in the Action Phase (None outside it)."""
            if a.code != "tm":
                return None
            w = api("admin", "GET", f"/games/{gid}/tm/waiting").json() or {}
            who = w.get("who") or []
            return who[0] if w.get("phase") == "Action Phase" and who and who[0] in seat else None

        def tm_end_impulse(f):
            """TM: the impulse ends after its card; an event still waiting is done by hand first."""
            if a.code != "tm":
                return
            if act(f, "POST", f"/games/{gid}/tm/impulse/done").status_code >= 300:
                act("moderator", "POST", f"/games/{gid}/tm/event", json={"action": "skip"})
                act(f, "POST", f"/games/{gid}/tm/impulse/done")

        hooked: dict = {}

        def ie_case_setup(case):
            """IE (design 9.4): the recorded case of one phase. Returns (hook, play's options):
            the hook stages, through the moderator's and the players' own routes, what the bot
            would not reach by itself, at the first impulse of turn 1."""
            def mod_markers(fn):
                gv = api("admin", "GET", f"/games/{gid}").json().get("game_variables") or {}
                ms = fn([dict(m) for m in gv.get("ie_markers") or []])
                act("moderator", "PATCH", f"/games/{gid}/variables",
                    json={"game_variables": {"ie_markers": ms}})

            def answer_naval():
                for _ in range(40):
                    b = (api("admin", "GET", f"/games/{gid}").json().get("game_variables") or {}).get("ie_naval")
                    if not b:
                        return True
                    w = (api("admin", "GET", f"/games/{gid}/ie/seq").json().get("waiting") or {}).get("who") or []
                    who = next((x for x in w if x in seat), None)
                    r = act(who or "moderator", "POST", f"/games/{gid}/ie/naval-battle/answer", json={})
                    if r.status_code >= 300:
                        raise SystemExit(f"the naval battle's {b.get('step')}: {r.text[:200]}")
                return False

            def first(t, f, st):
                return t == 1 and not hooked.get("done") and not (st.get("impulse") or {}).get("open")

            if case == "war":
                return None, {"war_rate": 0.6}
            if case == "gw":
                return None, {"gw_turns": 1, "max_steps": 600}
            if case == "crisis":
                # World Tension at 5 (3.7), the Great War left to the table ("gw" off): the roll only
                api("admin", "POST", f"/games/{gid}/ie/seq/switch", json={"rules": {"auto": ["end", "move", "war"]}})
                mod_markers(lambda ms: [dict(m, space="wtt.5") if m.get("type") == "wtt" else m for m in ms])

                def crisis(t, f, st):
                    if not first(t, f, st):
                        return False
                    hooked["done"] = True
                    p = api(seat[f], "GET", f"/games/{gid}/ie/gw/panel", params={"faction": f}).json()
                    row = next((r for r in (p.get("crisis") or {}).get("rows") or [] if r["ok"] and r["default"]), None) \
                        or next((r for r in (p.get("crisis") or {}).get("rows") or [] if r["ok"]), None)
                    if row and act(f, "POST", f"/games/{gid}/ie/action",
                                   json={"kind": "gw_crisis", "args": {"row": row["row"]}}).status_code < 300:
                        hooked["crisis_rolled"] = 1
                    return True
                return crisis, {}
            if case == "naval":
                def naval(t, f, st):
                    if not first(t, f, st):
                        return False
                    hooked["done"] = True
                    enemy = "russia" if f != "russia" else "germany"
                    sq = lambda p, n: [{"kind": "piece", "type": f"{p}_sq", "space": "baltic", "face": 0} for _ in range(n)]
                    mod_markers(lambda ms: [m for m in ms if m.get("space") != "baltic"] + sq(f, 2) + sq(enemy, 2))
                    # the moderator starts it: at peace a player fights no naval battle (12.17), refused in "enforce"
                    r = act("moderator", "POST", f"/games/{gid}/ie/naval-battle", params={"faction": f},
                            json={"space": "baltic", "against": [enemy]})
                    if r.status_code < 300 and answer_naval():
                        hooked["naval_fought"] = 1
                    return True
                return naval, {}
            if case == "italy":
                def italy(t, f, st):
                    if not first(t, f, st):
                        return False
                    hooked["done"] = True
                    from app.castle import models as _cm
                    _db = SessionLocal()
                    try:
                        row = (_db.query(_cm.CastleGameCardInstance).join(_cm.CastleCard)
                               .filter(_cm.CastleGameCardInstance.game_id == gid,
                                       _cm.CastleCard.card_natural_id == "IE-030").first())
                        iid = row.id if row else None
                    finally:
                        _db.close()
                    act("moderator", "POST", f"/games/{gid}/admin/move-card",
                        json={"instance_id": iid, "target_state": "in_hand", "target_faction": f})
                    m = api(seat[f], "GET", f"/games/{gid}/ie/impulse/menu", params={"faction": f}).json()
                    o = next((o for o in m.get("options") or [] if o["kind"] == "play" and o["ok"]
                              and o["args"].get("instance_id") == iid), None)
                    if o and act(f, "POST", f"/games/{gid}/ie/action", json={"kind": "play", "args": o["args"]}).status_code < 300:
                        hooked["italy_played"] = 1
                    return True
                return italy, {}
            return None, {}

        if a.code == "ie" and a.ie_seq:
            # IE-1: the sequence on and enforced; the audit bot plays every impulse in order
            from tests import ie_audit
            rules = {"order": "enforce", "cp": "enforce"}
            if a.ie_case:               # a phase's case: every rule group enforced, as the audit bot's own games
                from app.castle.games.ie import sequence as _S
                rules = {g: "enforce" for g in _S.GROUPS}
            api("admin", "POST", f"/games/{gid}/ie/seq/switch", json={"rules": rules}).raise_for_status()
            found: list = []
            hook, kw = ie_case_setup(a.ie_case)
            stats = ie_audit.play(api, gid, a.turns, rnd, found, seat, hook=hook, **kw)
            print(f"IE sequence: turns {stats.get('from')} -> {stats.get('to')}, findings {found or 'none'}; {stats}", flush=True)
            if found:                   # a case is recorded only from a clean game
                raise SystemExit(f"IE sequence findings: {found}")
            need = {"war": "wars", "naval": "naval_fought", "italy": "italy_played", "crisis": "crisis_rolled",
                    "gw": "gw_turns"}.get(a.ie_case)
            if need and not (stats.get(need) or hooked.get(need)):
                raise SystemExit(f"IE case {a.ie_case}: the play never reached it ({need}); try another seed")
        if a.code == "ie" and not a.ie_seq:
            # the scripted game is one kept by hand, as the games begun before the sequence (IE-1)
            api("admin", "POST", f"/games/{gid}/ie/seq/switch", json={"on": False}).raise_for_status()
        for turn in range(0 if (a.code == "ie" and a.ie_seq) else a.turns):
            preludes()
            passed = set()
            for _ in range(a.steps):
                live = [f for f in FACTIONS[a.code] if f not in passed]
                if not live:
                    break
                f = rnd.choice(live)
                cur = tm_turn_of()
                if cur:
                    f = cur
                cards = hand(f)
                roll = rnd.random()
                if not cards or roll < 0.08:
                    act(f, "POST", f"/games/{gid}/end-turn")
                    passed.add(f)
                elif roll < 0.50:
                    c = rnd.choice(cards)
                    act(f, "POST", f"/games/{gid}/cards/{c['id']}/play",
                        json={"play_type": "event" if rnd.random() < 0.3 else "ops", "notes": "scripted"})
                    tm_end_impulse(f)
                elif roll < 0.62:
                    c = rnd.choice(cards)
                    drop(f, c)
                elif roll < 0.72 and a.code != "tm":    # TM: the free roller is the moderator's only
                    act(f, "POST", f"/games/{gid}/dice", json={"sides": 6, "count": rnd.randint(1, 4), "comment": "scripted"})
                elif roll < 0.90:
                    board_edit(f)
                else:
                    act(f, "POST", f"/games/{gid}/message", json={"message": f"step {rnd.randint(1, 999)}", "faction": f})
            def pass_all():
                if a.code == "tm":
                    # 11.0: in impulse order; a pass out of it is only planned
                    for _ in range(80):
                        f = tm_turn_of()
                        if not f:
                            break
                        before = accepted["n"]
                        pass_one(f)
                        if tm_turn_of() == f:           # could not pass: a card for its impulse, or a discard
                            cs = hand(f)
                            if cs and act(f, "POST", f"/games/{gid}/cards/{cs[0]['id']}/play",
                                          json={"play_type": "ops", "notes": "scripted"}).status_code < 300:
                                tm_end_impulse(f)
                            elif cs:
                                drop(f, cs[-1])
                            elif accepted["n"] == before:
                                break
                    return
                for f in FACTIONS[a.code]:
                    pass_one(f)

            def pass_one(f):
                import re
                if True:
                    for _ in range(4):
                        r = act(f, "POST", f"/games/{gid}/end-turn")
                        if r.status_code < 300 or "already passed" in r.text:
                            break
                        m = re.search(r"Must play before passing: ([^\"]+?)\"", r.text)
                        if m:   # cards that must be played first: a home card, or down to the admin limit
                            def play(c):
                                if act(f, "POST", f"/games/{gid}/cards/{c['id']}/play", json={"play_type": "ops", "notes": "scripted"}).status_code >= 300:
                                    act(f, "POST", f"/games/{gid}/cards/{c['id']}/play", json={"play_type": "event", "notes": "scripted"})
                                tm_end_impulse(f)
                                if a.code == "tm":
                                    return True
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
                                drop(f, c)
                            continue
                        break
            pass_all()
            national_goals()
            pass_all()
            if a.code == "tm":
                act("moderator", "POST", f"/games/{gid}/tm/apply-forced-events")
                # the Winter rolls (18.3, 18.5, 18.8): rolled by the server; one that needs
                # a choice at the table is marked done by hand
                RANK = {"algiers": 0.5, "discard": 1, "plague": 2, "disband": 3, "home": 4, "fleet": 5}
                for _ in range(60 if MIX else 3):
                    rs = api("admin", "GET", f"/games/{gid}/tm/resources")
                    todo = [it for it in (rs.json().get("items") if rs.status_code == 200 else []) if not it.get("done")]
                    if not todo:
                        break
                    if MIX:
                        # rule 18's order; the 18.8 rolls are CASTLE's once Naos and squadrons are placed
                        todo.sort(key=lambda it: RANK.get(it["kind"], 6))
                        todo = [it for it in todo if it.get("pending") or not it.get("auto_wait")]
                        if not todo:
                            continue
                        it = todo[0]
                        if it.get("pending"):
                            act("moderator", "POST", f"/games/{gid}/tm/resources/by-hand", json={"key": it["key"]})
                        elif act("moderator", "POST", f"/games/{gid}/tm/resources/roll",
                                 json={"key": it["key"]}).status_code >= 300:
                            act("moderator", "POST", f"/games/{gid}/tm/resources/by-hand", json={"key": it["key"]})
                        continue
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
                                         if sp else {"space": "none"})
                        act(f, "POST", f"/games/{gid}/tm/replacements", json={"faction": f, "picks": picks})
            if a.code == "ie":      # 20.1: once every power has passed, each chooses its Militarism (13 Dec 2026)
                for f in FACTIONS["ie"]:
                    act(f, "POST", f"/games/{gid}/ie/militarism", json={"kind": "army"})
            act("moderator", "POST", f"/games/{gid}/advance-turn")
            if PIP_MIX:
                # the Winter Conclave holds the deal back: the chooser seats a Pope
                con = (game().get("game_variables") or {}).get("pip_conclave") or {}
                if con.get("active") and con.get("mode") == "simple" and con.get("candidates"):
                    act(con.get("chooser") or "moderator", "POST", f"/games/{gid}/pip/conclave/choose",
                        json={"pope_key": rnd.choice(con["candidates"])})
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
