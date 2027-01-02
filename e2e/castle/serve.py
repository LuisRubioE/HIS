#!/usr/bin/env python3
"""Seed a fresh CASTLE database and serve the app, for the browser smoke tests.

    python e2e/castle/serve.py --port 8781 --manifest /tmp/castle-e2e.json

1. A fresh database: a new SQLite file by default, or --database-url (a
   Postgres database is wiped first).
2. The schema (create_all: the app cannot start on an empty database), the
   synthetic card catalog and users of the pytest suite (backend/tests/seeding.py).
3. One game of each type (vq, tm, ie, pip): the admin as moderator, p1.. as players;
   and one more IE game with a war in its maneuver (ie_war, IE-5b), and one in the Great
   War's Outbreak (ie_gw, IE-7).
4. A JSON manifest for the tests: base URL, users with their tokens, game ids.
5. uvicorn on 127.0.0.1:<port> until killed.

The tokens are signed with SECRET_KEY, which this process sets (default
"castle-e2e-secret") before the app is imported, so server and tokens agree.
"""
import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"


def _ie_action_game(client, auth, users, game_players, FACTIONS, name):
    """One more IE game, brought to its Action Phase: (its id, the powers, menu(power), act(power, option))."""
    r = client.post("/api/castle/games", headers=auth, json={
        "game_type_code": "ie", "name": name, "players": game_players("ie", users)})
    assert r.status_code == 201, r.text[:500]
    gid = r.json()["id"]
    powers = FACTIONS["ie"]
    seat = {f: f"p{i + 1}" for i, f in enumerate(powers)}
    h = lambda f: {"Authorization": f"Bearer {users[seat[f]]['token']}"}
    # the Diplomacy's Ready gate (games/ie/negotiation.py): the moderator ends the negotiation
    client.post(f"/api/castle/games/{gid}/diplomacy/negotiation", headers=auth, json={"end": True})
    for _ in range(20):
        d = client.get(f"/api/castle/games/{gid}/diplomacy", headers=auth).json()
        if d.get("status") != "active":
            break
        client.post(f"/api/castle/games/{gid}/diplomacy/end-round", headers=h(d["current_proposer_faction"]))
    act = lambda f, o: client.post(f"/api/castle/games/{gid}/ie/action", params={"faction": f}, headers=auth,
                                   json={"kind": o["kind"], "args": o["args"]})
    menu = lambda f: client.get(f"/api/castle/games/{gid}/ie/impulse/menu", params={"faction": f}, headers=auth).json()
    for f in powers:
        o = next((o for o in menu(f)["options"] if o["kind"] == "home_card" and o["ok"]), None)
        if o:
            act(f, o)
    return gid, powers, menu, act


def _ie_event_game(client, auth, users, game_players, FACTIONS):
    """The cards' events and the response cards: Germany (p1) holds Cossacks when Russia loses stability (its
    private question is open) and Powder Keg, whose event asks for a choice; the impulse is Germany's."""
    import json as _json
    from sqlalchemy.orm.attributes import flag_modified
    from app.database import SessionLocal
    from app.castle import models as cm
    from app.castle.games.ie import events as EV
    from app.castle.games.ie import stability as STAB
    gid, powers, menu, act = _ie_action_game(client, auth, users, game_players, FACTIONS, "e2e ie events")
    texts = {c["card_natural_id"]: c for c in _json.loads((BACKEND / "app/castle/games/ie/catalog.json").read_text())}
    db = SessionLocal()
    try:
        g = db.get(cm.CastleGame, gid)
        gv = dict(g.game_variables)
        g.game_variables = dict(gv, ie_seq=dict(gv["ie_seq"], impulse=dict(gv["ie_seq"]["impulse"], active="germany")))
        me = next(p for p in g.players if p.faction == "germany")
        ids = {}
        for nid in ("IE-089", "IE-053"):
            c = texts[nid]
            card = db.query(cm.CastleCard).filter_by(game_type_code="ie", card_natural_id=nid).first()
            if card is None:
                card = cm.CastleCard(game_type_code="ie", card_natural_id=nid, name=c["name"], card_type=c.get("type"),
                                     deck_type="main", ops_value=c.get("ops_value"), available_from_turn=99,
                                     mandatory_event=False, description=c.get("description"))
                db.add(card)
                db.flush()
            i = cm.CastleGameCardInstance(game_id=gid, card_id=card.id, deck_type="main", turn_entered=1, state="in_hand",
                                          held_by_player_id=me.id)
            db.add(i)
            db.flush()
            ids[nid] = i.id
        db.commit()
        EV.nudge(db, g, None, "e2e")                 # the board as it stands is known
        ms = [dict(m) for m in g.game_variables["ie_markers"]]
        STAB.change(ms, "russia", -1)
        g.game_variables = dict(g.game_variables, ie_markers=ms)
        flag_modified(g, "game_variables")
        EV.nudge(db, g, None, "e2e")
        db.commit()
    finally:
        db.close()
    return {"id": gid, "factions": powers, "player": "p1", "player_faction": "germany", "cards": ids}


def _ie_war_game(client, auth, users, game_players, FACTIONS):
    """IE-5b: one more IE game whose war (Germany against France) is in its maneuver, written
    directly as IE-5a leaves it (ie_seq["war"]); a German army waits in Westphalia and the
    French 2nd Army has left Alsace-Lorraine (the smoke check marches into it)."""
    from sqlalchemy.orm.attributes import flag_modified
    from app.database import SessionLocal
    from app.castle import models as cm
    gid, powers, menu, act = _ie_action_game(client, auth, users, game_players, FACTIONS, "e2e ie war")
    # the war's rules in "enforce": the map lights only what the server accepts
    assert client.post(f"/api/castle/games/{gid}/ie/seq/switch", headers=auth,
                       json={"rules": {"war": "enforce"}}).status_code < 300
    db = SessionLocal()
    try:
        g = db.get(cm.CastleGame, gid)
        gv = dict(g.game_variables)
        st = dict(gv["ie_seq"], impulse=dict(gv["ie_seq"]["impulse"], active="germany"))
        g.game_variables = dict(gv, ie_seq=st)
        flag_modified(g, "game_variables")
        db.commit()
        play = next(o for o in menu("germany")["options"] if o["kind"] == "play" and o["ok"] and o["args"]["use"] == "cp")
        assert act("germany", play).status_code < 300
        db.expire_all()
        g = db.get(cm.CastleGame, gid)
        gv = dict(g.game_variables)
        st = dict(gv["ie_seq"])
        st["war"] = {"attacker": "germany", "n": st["impulse"]["n"], "defender": "france",
                     "sides": {"attacker": ["germany"], "defender": ["france"]}, "aim": "conquest", "targets": [],
                     "stage": "maneuver", "initiative": ["germany", "france"], "turn_of": "germany",
                     "budget": {"germany": 5, "france": 5}, "passed": []}
        ms = [m for m in gv["ie_markers"] if m.get("type") != "france_army_2"]
        ms.append({"kind": "piece", "type": "germany_army_3", "space": "westphalia"})
        g.game_variables = dict(gv, ie_seq=st, ie_markers=ms)
        # Militarism's army step (20.1), as the End Phase asks it; Germany with room for one
        ms[:] = [m for m in ms if m["type"] not in ("germany_army_1", "germany_army_2")]
        from app.castle.games.ie import militarism as MIL
        st = dict(st, pending=list(st.get("pending") or []) + MIL.ask(db, g, ["germany"], None, "e2e", 1))
        g.game_variables = dict(g.game_variables, ie_seq=st)
        flag_modified(g, "game_variables")
        db.commit()
    finally:
        db.close()
    return {"id": gid, "factions": powers, "player": "p1", "player_faction": powers[0]}


def _ie_gw_game(client, auth, users, game_players, FACTIONS):
    """IE-7: one more IE game in the Great War's Outbreak: the map on, Germany and Austria in the
    Triple Alliance, the UK, France and Russia in the Triple Entente, and the Great War detonated
    by the moderator: each alliance's order of its players waits (the smoke check gives Germany's)."""
    from sqlalchemy.orm.attributes import flag_modified
    from app.database import SessionLocal
    from app.castle import models as cm
    from app.castle.games.ie import control as C
    r = client.post("/api/castle/games", headers=auth, json={
        "game_type_code": "ie", "name": "e2e ie great war", "players": game_players("ie", users)})
    assert r.status_code == 201, r.text[:500]
    gid = r.json()["id"]
    powers = FACTIONS["ie"]
    box = {"germany": "ta_committed", "austria": "ta_committed", "uk": "te_committed", "france": "te_committed",
           "russia": "te_committed"}
    db = SessionLocal()
    try:
        g = db.get(cm.CastleGame, gid)
        ms = [dict(m) for m in C._real_dict()["initialMarkers"]]
        for m in ms:
            p = m["type"][:-len("_alliance")] if m["type"].endswith("_alliance") else None
            if p in box:
                m["space"] = f"alliance.{box[p]}"
        g.game_variables = dict(g.game_variables, ie_board=True, ie_markers=ms)
        flag_modified(g, "game_variables")
        db.commit()
    finally:
        db.close()
    r = client.post(f"/api/castle/games/{gid}/ie/detonate-war", headers=auth,          # by hand, the moderator only
                    params={"faction": powers[0]})
    assert r.status_code < 300, r.text[:500]
    return {"id": gid, "factions": powers, "player": "p1", "player_faction": powers[0]}


# The TM games of tm-page.test.js: each case its own, France (p4) in turn in Turn 4's Action Phase. "gate": after its
# last action, while Spain has a moment for its response cards; "over": ended, won by the Muslim player; "siege": Spain
# besieges Málaga with eight units, and France holds Sabotaged Port Entrance; "headline": the Headlines not chosen yet;
# "crown": revealed, Spain's is the first: The Crown of Aragon.
# "walls": the Castilians enter Barcelona, and France is asked for the four Catalans there.
TM_PAGE = ("act_desktop", "act_phone", "lost_desktop", "lost_phone", "event_desktop", "event_phone", "gate", "over", "siege", "headline", "crown_desktop", "crown_phone", "walls", "deal")


def _tm_page_games(client, auth, users, game_players, FACTIONS):
    from app.database import SessionLocal
    from app.castle import models as cm, deck_engine
    from tests.conftest import tm_headlines_over
    texts = {c["card_natural_id"]: c for c in json.loads((BACKEND / "app/castle/games/tm/catalog.json").read_text())}
    out = {}
    for name in TM_PAGE:
        r = client.post("/api/castle/games", headers=auth, json={
            "game_type_code": "tm", "name": f"tm {name}", "players": game_players("tm", users)})
        assert r.status_code == 201, r.text[:500]
        gid = r.json()["id"]
        db = SessionLocal()
        try:
            g = db.get(cm.CastleGame, gid)
            g.current_turn = 4
            for q in db.query(cm.CastleDiplomacyPhase).filter_by(game_id=gid):
                q.status = "completed"
            db.add(cm.CastleDiplomacyPhase(game_id=gid, turn_number=4, status="completed", current_proposer_index=0))
            crown = name.startswith("crown")
            me = next(p for p in g.players if p.faction == ("spain" if crown else "france"))
            for i in db.query(cm.CastleGameCardInstance).filter_by(game_id=gid, state="in_hand"):
                i.state, i.held_by_player_id = "in_deck", None
            ids = {}
            # its two Home cards, with their real texts
            for nid in ("TM-007", "TM-055") if crown else ("TM-008", "TM-009") + (("TM-055",) if name == "siege" else ("TM-074", "TM-124", "TM-097") if name == "headline" else ()):
                c = texts[nid]
                k = db.query(cm.CastleCard).filter_by(game_type_code="tm", card_natural_id=nid).first()
                if k is None:
                    k = cm.CastleCard(game_type_code="tm", card_natural_id=nid)
                    db.add(k)
                k.name, k.card_type, k.deck_type, k.ops_value = c["name"], c["type"], c["deck_type"], c["ops_value"]
                k.is_home_card, k.home_card_faction, k.available_from_turn = bool(c["home_card_faction"]), c["home_card_faction"], 99
                k.after_event_action, k.mandatory_event, k.description = c["after_event_action"], False, c.get("description")
                db.flush()
                i = cm.CastleGameCardInstance(game_id=gid, card_id=k.id, deck_type=k.deck_type, turn_entered=1, state="in_hand",
                                              held_by_player_id=me.id)
                db.add(i)
                db.flush()
                ids[nid] = i.id
            imp = {"turn": 4, "n": 1, "current": "france", "log": [], "passes": 0}
            gv = dict(g.game_variables, forced_events_applied_turn=4)
            if name == "gate":
                imp["log"] = [{"n": 1, "player": "france", "kind": "ops", "card": "Power of the Crown", "cp": 5,
                               "spent": [{"cp": 1, "what": "militia"}]}]
                gv["tm_impulse_gate"] = {"turn": 4, "n": 1, "kind": "action", "next": "france", "waiting": ["spain"]}
            if name == "siege":
                from app.castle.games.tm import diplomacy, sieges
                inf = lambda q, n: [{"kind": "unit", "space": "malaga", "ctype": f"{q}.inf.1", "v": 1, "face": "R"} for _ in range(n)]
                gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("space") != "malaga" or m.get("kind") == "control"] + inf("castile", 8) + inf("nasrid", 1)
                diplomacy._set_relation(gv, "nasrid", "spain", "war")
                gv = sieges.record(gv, "malaga", "spain", ["castile"], "muslim", ["nasrid"], 3, 0)
            if name == "walls":
                imp["current"] = "spain"
                unit = lambda q, s: {"kind": "unit", "space": s, "ctype": f"{q}.inf.1", "v": 1, "face": "R"}
                gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("space") not in ("barcelona", "lerida", "vic") or m.get("kind") == "control"] \
                    + [unit("castile", "lerida") for _ in range(8)] + [unit("catalonia", "barcelona") for _ in range(4)]
            if name == "over":
                gv["tm_victory"] = {"type": "time_limit", "winners": ["muslim"], "turn": 7}
                g.status = "completed"
                for p in g.players:
                    p.passed_current_turn = True
                deck_engine._log(db, gid, 7, me.user_id, "The moderator", "game_completed",
                                 {"reason": "tm_victory", "victory": gv["tm_victory"]})
            deck_engine._tm_save_gv(db, g, dict(gv, tm_impulse=imp))
            db.commit()
            if name == "walls":            # the Castilians enter Barcelona: France is asked for its Catalans
                from app.castle.games.tm import engagement as eng
                from app.castle.games.tm.engagement_db import DbPort
                g.current_phase = "impulse"
                picks = eng.picks_of(g.game_variables, "lerida", ["castile"])
                st = eng.start(DbPort(db, g, me.user_id, "Spain"), "lerida", "barcelona", picks, by="Spain")
                assert st["step"] == "avoid" and st["waiting"] == ["france"], st
                db.commit()
            if crown:
                ph = cm.CastleHeadlinesPhase(game_id=gid, turn_number=4, status="revealed", current_rank=1, extra_state={})
                ph.submissions.append(cm.CastleHeadlinesSubmission(player_id=me.id, headline_card_instance_id=ids["TM-007"],
                                                                   support_card_instance_id=ids["TM-055"], rank=1))
                for i in db.query(cm.CastleGameCardInstance).filter(cm.CastleGameCardInstance.id.in_(ids.values())):
                    i.state = "headlines_committed"
                db.add(ph)
                db.commit()
            elif name == "deal":             # the announcements of deals, the Muslim player the first (9.1)
                from app.castle.games.tm import negotiation
                from app.castle.games.tm import minors
                db.query(cm.CastleDiplomacyPhase).filter_by(game_id=gid, turn_number=4).one().status = "active"
                raw = dict(g.game_variables.get("tm_minors") or {})
                raw["venice"] = dict(raw.get("venice") or {}, infl=dict(minors.minor_state(g.game_variables, "venice", deck_engine._tm_board_def()["powers"])["infl"], muslim=3))
                deck_engine._tm_save_gv(db, g, negotiation.end(dict(g.game_variables, tm_minors=raw), 4))
                g.current_phase = "diplomacy"
                db.commit()
            elif name == "headline":
                db.add(cm.CastleHeadlinesPhase(game_id=gid, turn_number=4, status="pending", current_rank=0, extra_state={}))
                db.commit()
            else:
                tm_headlines_over(db, gid, 4)
        finally:
            db.close()
        out[name] = {"id": gid, "cards": ids}
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--port", type=int, default=8781)
    ap.add_argument("--database-url", default=os.environ.get("CASTLE_E2E_DATABASE_URL"),
                    help="default: a new SQLite file in a temporary directory")
    ap.add_argument("--manifest", default=str(ROOT / "e2e" / "castle" / "artifacts" / "manifest.json"))
    ap.add_argument("--tm-page", action="store_true", help="also the TM games of tm-page.test.js")
    ap.add_argument("--seed-only", action="store_true", help="seed and write the manifest, do not serve")
    args = ap.parse_args()

    url = args.database_url or f"sqlite:///{tempfile.mkdtemp(prefix='castle-e2e-')}/castle_e2e.db"
    os.environ["DATABASE_URL"] = url
    os.environ.setdefault("SECRET_KEY", "castle-e2e-secret")
    os.environ.setdefault("ENVIRONMENT", "test")
    os.environ.setdefault("CASTLE_COMMANDS", "record")
    sys.path.insert(0, str(BACKEND))

    from app.database import Base, SessionLocal, engine
    from app import models as _his_models  # noqa: F401  (registers the tables)
    from app.castle import models as _castle_models  # noqa: F401
    if engine.dialect.name == "postgresql":
        Base.metadata.drop_all(bind=engine)
    else:                                    # one writer at a time, as the game's lock does on Postgres (castle/locking.py)
        from sqlalchemy import event
        engine.update_execution_options(castle_one_writer=True)
        event.listen(engine, "connect", lambda c, _rec: c.execute("PRAGMA busy_timeout = 30000"))
    Base.metadata.create_all(bind=engine)

    from fastapi.testclient import TestClient
    from app.main import app
    from tests.seeding import FACTIONS, game_players, seed_users

    with TestClient(app) as client:          # runs the start-up migrations once
        db = SessionLocal()
        try:
            users = seed_users(db)
        finally:
            db.close()
        auth = {"Authorization": f"Bearer {users['admin']['token']}"}
        games = {}
        for code in ("vq", "tm", "ie", "pip", "cos"):
            r = client.post("/api/castle/games", headers=auth, json={
                "game_type_code": code, "name": f"e2e {code}", "players": game_players(code, users)})
            assert r.status_code == 201, (code, r.status_code, r.text[:500])
            g = r.json()
            games[code] = {"id": g["id"], "factions": FACTIONS[code],
                           # the player who plays the first faction (p1)
                           "player": "p1", "player_faction": FACTIONS[code][0]}
        games["ie_war"] = _ie_war_game(client, auth, users, game_players, FACTIONS)
        games["ie_events"] = _ie_event_game(client, auth, users, game_players, FACTIONS)
        games["ie_gw"] = _ie_gw_game(client, auth, users, game_players, FACTIONS)
        if args.tm_page:
            games["tm_page"] = dict(_tm_page_games(client, auth, users, game_players, FACTIONS), id="+")

    base = f"http://127.0.0.1:{args.port}"
    manifest = {"base_url": base, "database_url": url.split("@")[-1], "users": users, "games": games}
    Path(args.manifest).parent.mkdir(parents=True, exist_ok=True)
    Path(args.manifest).write_text(json.dumps(manifest, indent=2))
    seeded = ", ".join(f"{c}={g['id']}" for c, g in games.items())
    print(f"castle-e2e: seeded {seeded}; manifest {args.manifest}", flush=True)
    if args.seed_only:
        return

    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
