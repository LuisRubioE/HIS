"""Test data shared by the pytest suite (conftest.py) and the browser smoke
tests (e2e/castle/serve.py): the factions per game type, a synthetic card
catalog and the test users.

Import this only after DATABASE_URL is set: the models import the database
module, which builds the engine from it."""
from app import models as his_models
from app.auth import create_access_token, hash_password
from app.castle import models as cm

FACTIONS = {
    "vq": ["ottoman", "spain", "england", "france", "hre", "protestant"],
    "tm": ["muslim", "portugal", "spain", "france"],
    "pip": ["seljuk", "byzantium", "hre", "normandy", "papacy"],
    "ie": ["germany", "uk", "france", "austria", "russia", "ottoman"],
    "cos": ["jerusalem", "antioch", "artoquids", "fatimids", "byzantium", "seljuk"],
}
PREFIX = {"vq": "VQ", "tm": "TM", "pip": "PIP", "ie": "IE", "cos": "COS"}
USER_NAMES = ["admin"] + [f"p{k}" for k in range(1, 8)]


def seed_catalog(db):
    """A small synthetic catalog per game: 40 main-deck cards (ids 500+, clear
    of the cards the engine special-cases) and one home card per faction."""
    for code, factions in FACTIONS.items():
        if code == "cos":            # Castles of Sand loads its own catalogue (games/cos/cards.csv)
            continue
        p = PREFIX[code]
        for i in range(40):
            db.add(cm.CastleCard(game_type_code=code, card_natural_id=f"{p}-{500 + i}", name=f"{p} card {i}",
                                 card_type="event", deck_type="main", ops_value=1 + i % 4))
        for j, f in enumerate(factions):
            db.add(cm.CastleCard(game_type_code=code, card_natural_id=f"{p}-{900 + j}", name=f"{f} home",
                                 card_type="home", deck_type="main", ops_value=3, is_home_card=True,
                                 home_card_faction=f))
            if code == "vq" and j == 0:    # VQ's treasures deck (Spain's and Portugal's boards)
                for k in range(12):
                    db.add(cm.CastleCard(game_type_code="vq", card_natural_id=f"VQ-{700 + k}",
                                         name=f"treasure {k}", card_type="treasure", deck_type="treasures",
                                         ops_value=1))
            if code == "ie":    # each power's private National Goals deck
                for k in range(10):
                    db.add(cm.CastleCard(game_type_code="ie", card_natural_id=f"IE-{300 + j * 10 + k}",
                                         name=f"{f} goal {k}", card_type="event", deck_type="ng",
                                         ops_value=0, home_card_faction=f))
    db.commit()


def seed_users(db):
    """admin (an admin) and p1..p7 (players), plus the catalog if there is none.
    Returns {name: {"id", "email", "token"}}; the tokens are signed with the
    process's SECRET_KEY."""
    out = {}
    for name in USER_NAMES:
        u = his_models.User(first_name=name, last_name="Test", email=f"{name}@castle.test",
                            hashed_password=hash_password("x"),
                            role=his_models.UserRole.admin if name == "admin" else his_models.UserRole.player)
        db.add(u)
        db.flush()
        out[name] = {"id": u.id, "email": u.email, "token": create_access_token({"sub": u.email, "tv": 0})}
    if not db.query(cm.CastleCard).count():
        seed_catalog(db)
    db.commit()
    return out


def game_players(code, users, moderator=True):
    """The players list for POST /games: p1.. in FACTIONS order, the admin as moderator."""
    players = [{"faction": f, "user_id": users[f"p{i + 1}"]["id"]} for i, f in enumerate(FACTIONS[code])]
    if moderator:
        players.append({"faction": "moderator", "user_id": users["admin"]["id"]})
    return players


# The rule groups an IE game started with before 23 Dec 2026 ("warn"); a new game stores them in
# "enforce" now (sequence.NEW_RULES). A test module sets IE_RULES = IE_WARN to have its new games put
# back in "warn" (tests/conftest.py, new_game).
IE_WARN = {g: "warn" for g in ("order", "cp", "influence", "build", "move", "war")}


def cos_answers(y, cos: dict) -> dict:
    """Castles of Sand: whoever is asked whether they neutralize the revealed Main Event lets it
    happen. ``y(faction, **body)`` posts to /cos/year. Returns the year's state."""
    for f in list((cos.get("event") or {}).get("ask") or []):
        r = y(f, action="let", card=cos["event"]["id"])
        cos = r.get("cos", r)
    return cos
