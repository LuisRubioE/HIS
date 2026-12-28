"""The games draw from their own generator, and every draw can be checked
from the seed (docs/CASTLE_FASE0_DISENO.md, 4)."""
import pytest

from app.castle import models as cm
from app.castle.rng import GameRng, commitment

GAME_TYPES = ("vq", "tm", "pip", "ie")


def _cmds(db, gid):
    db.expire_all()
    return db.query(cm.CastleCommand).filter_by(game_id=gid).order_by(cm.CastleCommand.seq).all()


def _rng_row(db, gid):
    return db.query(cm.CastleGameRng).filter_by(game_id=gid).order_by(cm.CastleGameRng.epoch.desc()).first()


@pytest.mark.parametrize("code", GAME_TYPES)
def test_creation_shuffles_with_the_game_generator(new_game, db, code):
    g = new_game(code)
    setup = _cmds(db, g["id"])[0]
    row = _rng_row(db, g["id"])
    assert row is not None and row.epoch == 0 and row.revealed_at is None
    assert (setup.rng_epoch, setup.rng_from) == (0, 0) and setup.rng_to == row.counter > 0
    assert any(d[1].startswith("shuffle/") for d in setup.rng_draws)
    # The commitment was published in the journal, and matches the seed.
    log = db.query(cm.CastleActionLog).filter_by(game_id=g["id"], action_type="rng_committed").order_by(cm.CastleActionLog.id).all()
    assert [e.action_data for e in log] == [{"epoch": 0, "commitment": commitment(bytes(row.seed))}]


def test_dice_are_reproducible_from_the_seed(new_game, admin_api, db):
    g = new_game("tm")
    r = admin_api("POST", f"/games/{g['id']}/dice", json={"sides": 6, "count": 5, "comment": "test"}).json()
    c = _cmds(db, g["id"])[-1]
    assert c.verb == "games.roll_dice" and c.rng_to - c.rng_from >= 5
    assert [d[2] for d in c.rng_draws] == r["results"]
    row = _rng_row(db, g["id"])
    assert GameRng(bytes(row.seed), c.rng_epoch, c.rng_from).dice(5) == r["results"]


def test_the_seed_never_reaches_a_client(new_game, admin_api, db):
    g = new_game("pip")
    seed_hex = bytes(_rng_row(db, g["id"]).seed).hex()
    for path in (f"/games/{g['id']}", f"/games/{g['id']}/log"):
        assert seed_hex not in admin_api("GET", path).text


def test_shuffle_does_not_depend_on_row_order(new_game, admin_api, db):
    """Reshuffling from the same generator position gives the same deck, so the
    order rows come back from the database does not matter."""
    g = new_game("vq")
    admin_api("POST", f"/games/{g['id']}/admin/reshuffle", json={}, params={"faction": "moderator"})
    c = _cmds(db, g["id"])[-1]
    order = {i.id: i.draw_order for i in db.query(cm.CastleGameCardInstance)
             .filter_by(game_id=g["id"], state="in_deck")}
    # Recompute: every deck type in name order, its cards in id order.
    row = _rng_row(db, g["id"])
    rng = GameRng(bytes(row.seed), c.rng_epoch, c.rng_from)
    by_type = {}
    for i in db.query(cm.CastleGameCardInstance).filter_by(game_id=g["id"], state="in_deck"):
        by_type.setdefault(i.deck_type, []).append(i.id)
    expected = {}
    for dt in sorted(by_type):
        ids = sorted(by_type[dt])
        for iid, pos in zip(ids, rng.shuffled(list(range(1, len(ids) + 1)))):
            expected[iid] = pos
    assert order == expected
