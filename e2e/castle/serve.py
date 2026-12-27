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
        flag_modified(g, "game_variables")
        db.commit()
    finally:
        db.close()
    return {"id": gid, "factions": powers, "player": "p1", "player_faction": powers[0]}


def _ie_gw_game(client, auth, users, game_players, FACTIONS):
    """IE-7: one more IE game in the Great War's Outbreak: the map on, Germany and Austria in the
    Triple Alliance, the UK, France and Russia in the Triple Entente, and the Great War detonated
    by Germany (p1): each alliance's order of its players waits (the smoke check gives Germany's)."""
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
    p1 = {"Authorization": f"Bearer {users['p1']['token']}"}
    r = client.post(f"/api/castle/games/{gid}/ie/detonate-war", headers=p1, params={"faction": powers[0]})
    assert r.status_code < 300, r.text[:500]
    return {"id": gid, "factions": powers, "player": "p1", "player_faction": powers[0]}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--port", type=int, default=8781)
    ap.add_argument("--database-url", default=os.environ.get("CASTLE_E2E_DATABASE_URL"),
                    help="default: a new SQLite file in a temporary directory")
    ap.add_argument("--manifest", default=str(ROOT / "e2e" / "castle" / "artifacts" / "manifest.json"))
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
