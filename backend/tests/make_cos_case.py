"""Make the frozen Castles of Sand case: a game that starts in the middle.

A Castles of Sand game runs for months on staging while the code changes under
it. This case keeps a game's state as the code of today wrote it, in the middle
of a year (1111, an open battle with two tactics already picked in secret, the
third still to come), and the play that follows: the battle rolled, the year
finished, CASTLE's turn ended and the next New Year's bids, order and Main
Events. tests/test_replay_cases.py restores that state and replays the rest on
every run: if a change can no longer read a game already under way, or plays
it differently, the test says where.

    cd backend && python -m tests.make_cos_case --out tests/replay_cases/cos_midyear_battle.json

A deliberate rule change that alters the play is recorded by regenerating the
case (and saying so in the commit).
"""
import argparse
import hashlib
import os
import sys
import tempfile

ORDER = ["jerusalem", "antioch", "artoquids", "fatimids", "byzantium", "seljuk"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="make_cos_case")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)

    url = f"sqlite:///{tempfile.mkdtemp(prefix='castle-cos-')}/play.db"
    os.environ["DATABASE_URL"] = url
    os.environ.setdefault("SECRET_KEY", "castle-script-secret")
    os.environ.setdefault("ENVIRONMENT", "test")
    os.environ["CASTLE_COMMANDS"] = "record"
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

    from app.database import Base, SessionLocal, engine
    from app.main import app
    from fastapi.testclient import TestClient
    from tests.seeding import cos_answers as answers, game_players, seed_catalog, seed_users
    from app.castle.games.cos import year as YEAR
    from app.castle import rng as _rng

    Base.metadata.create_all(bind=engine)
    n = {"i": 0}

    def _seed():                     # fixed seeds: the same dice on any version of the code
        n["i"] += 1
        return hashlib.sha256(f"make_cos_case/{n['i']}".encode()).digest()
    _rng.new_seed = _seed

    with TestClient(app) as client:
        db = SessionLocal()
        try:
            seed_catalog(db)
            users = seed_users(db)
        finally:
            db.close()
        seat = {f: f"p{i + 1}" for i, f in enumerate(ORDER)}

        def call(who, method, path, ok=True, **kw):
            h = {"Authorization": f"Bearer {users[who]['token']}"}
            r = client.request(method, f"/api/castle{path}", headers=h, **kw)
            if ok and r.status_code >= 300:
                raise SystemExit(f"{method} {path} {kw.get('json')}: {r.status_code} {r.text[:300]}")
            return r

        r = call("admin", "POST", "/games", json={"game_type_code": "cos", "name": "frozen cos",
                                                   "players": game_players("cos", users)})
        gid = r.json()["id"]
        g = f"/games/{gid}"
        y = lambda f, **b: call(seat[f], "POST", f"{g}/cos/year", params={"faction": f}, json=b).json()["cos"]
        anyone = lambda **b: call("p2", "POST", f"{g}/cos/year", json=b).json()["cos"]
        bt = lambda f, **b: call(seat[f], "POST", f"{g}/cos/battle", params={"faction": f}, json=b).json()
        cos = lambda: call("admin", "GET", g).json()["game_variables"]["cos"]

        def main_card(f):
            hand = call(seat[f], "GET", f"{g}/hand", params={"faction": f}).json()
            return next(c["id"] for c in hand if c.get("state") == "in_hand" and c.get("deck_type") == "main")

        def new_year(k):
            c = cos()
            for i, f in enumerate(ORDER):
                c = y(f, action="bid", n=min(int(c["cp"].get(f, 0)), (i + k) % 4))
            j = -1
            while c["stage"] == "order":
                j += 1
                f = next(x for x in c["picks"]["queue"] if x not in c["picks"]["done"])
                later = [x for x in c["order"] if x not in c["picks"]["done"] and x != f]
                c = y(f, action="pick", swap_with=later[-1]) if j == 0 and later else y(f, action="pick")
            for f in c["order"]:
                c = y(f, action="main", card=main_card(f))
            return c

        def finish_turn(c, t, battle_first=None):
            dom = c["dominant"]
            if not c.get("revealed"):
                c = answers(y, y(dom, action="reveal"))
            if battle_first:
                battle_first()
                c = cos()
            if t in (1, 4):
                ready = [x for x in ("campaign", "civic", "political", "religious")
                         if (c.get("council", {}).get(dom) or {}).get(x, "ready") == "ready"]
                if ready:
                    y(dom, action="act", council=ready[0], on=next(iter(YEAR.council_places(call("admin", "GET", g).json()["game_variables"], dom)), None))
                    c = y(dom, action="next")
            while c["active"] != dom:
                c = y(c["active"], action="pass")
            c = y(dom, action="pass")
            if t == 1:
                for f in ORDER:
                    call(seat[f], "POST", f"{g}/cos/control", params={"faction": f}, json={"action": "trade"})
                call(seat["seljuk"], "POST", f"{g}/cos/control", params={"faction": "seljuk"}, json={"action": "harvest"})
            for i in range(len(c["interim_steps"]) - 1):
                anyone(action="step", n=i)
            if t == 6:
                anyone(action="offboard")
            call(seat["byzantium"], "POST", f"{g}/cos/relations/resolve", params={"faction": "byzantium"})
            return anyone(action="end_interim")

        def end_year():
            for f in ORDER:
                call(seat[f], "POST", f"{g}/end-turn", params={"faction": f})
            call("admin", "POST", f"{g}/advance-turn")

        for f, ids in (cos().get("offers") or {}).items():
            call(seat[f], "POST", f"{g}/cos/keep-offer", params={"faction": f}, json={"keep": ids[0]})

        # 1110, the whole year
        c = new_year(0)
        for t in range(1, 7):
            c = finish_turn(c, t)
        end_year()

        # 1111: the first turn's Main Event, then a battle; the snapshot is
        # taken with two tactics picked in secret and the third still to come
        c = new_year(1)
        dom = c["dominant"]
        c = answers(y, y(dom, action="reveal"))
        bt("jerusalem", action="open", where="Ascalon", attackers=["jerusalem", "antioch"], defenders=["fatimids"])
        bt("jerusalem", action="pair", pairs=[{"attackers": ["jerusalem", "antioch"], "defenders": ["fatimids"]}])
        bt("jerusalem", action="pick", tactic="VS", noble="Baldwin I",
           detail=[{"n": 2, "s": "H", "cav": "heavy"}, {"n": 1, "s": "P", "vet": True}], adv=1)
        bt("antioch", action="pick", tactic="FD", detail=[{"n": 3, "s": "M"}])
        snap = call("admin", "POST", f"{g}/admin/snapshot").json()
        print(f"snapshot {snap['id']} at command {snap['command_seq']}", flush=True)

        def battle():
            bt("fatimids", action="pick", tactic="FD", detail=[{"n": 4, "s": "M"}, {"n": 1, "s": "P"}], adv=2,
               shields="routs")
            bt("jerusalem", action="roll")
            bt("antioch", action="next")
            bt("jerusalem", action="pick", tactic="FD", detail=[{"n": 3, "s": "H"}])
            bt("antioch", action="pick", tactic="FR", detail=[{"n": 1, "s": "M"}])
            bt("fatimids", action="pick", tactic="FD", detail=[{"n": 4, "s": "M"}], gift=1)
            bt("fatimids", action="roll")
            bt("fatimids", action="end", result="The Fatimids hold Ascalon")
        c = finish_turn(c, 1, battle_first=battle)
        for t in range(2, 7):
            c = finish_turn(c, t)
        end_year()
        new_year(2)                  # 1112: the bids, the order and the Main Events

    from app.castle.replay import export_case, load_case
    case = load_case(url, gid, start="manual")
    return export_case(case, a.out, allow_unrevealed=True)


if __name__ == "__main__":
    sys.exit(main())
