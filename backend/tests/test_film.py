"""The replay of a finished game (castle/film.py): every hand face up, so nobody gets it before
the end; the states are the ones the game went through; nothing of the game is written."""
import copy

import pytest

from app.castle import commands, film as F, models as cm
from app.castle.fingerprint import state_document
from app.castle.game_types import spec_for

CODES = [c for c in ("vq", "tm", "pip", "ie", "cos") if spec_for(c).replay]


def _game(db, gid):
    db.expire_all()
    return db.get(cm.CastleGame, gid)


def _view(db, gid):
    g = _game(db, gid)
    return copy.deepcopy(F.view(state_document(db, g), F._hidden(g.game_type_code)))


def _command(db, gid, fn):
    game = _game(db, gid)
    commands.begin_command(db, game, verb="test.command", http_method="TEST", route="-", args={})
    fn(game)
    db.commit()
    db.info.pop("castle_cmd", None)


def _finish(db, gid):
    _command(db, gid, lambda g: setattr(g, "status", "completed"))


def _last(db, gid):
    db.expire_all()
    return db.query(cm.CastleCommand.seq).filter_by(game_id=gid).order_by(cm.CastleCommand.seq.desc()).first()[0]


def _edit(api, gid, **gv):
    api("PATCH", f"/games/{gid}/variables", json={"game_variables": gv}, params={"faction": "moderator"})


def _play(db, gid, admin_api, n=6):
    """Some recorded plays that change cards, variables and the turn; the state after each."""
    seen = {_last(db, gid): _view(db, gid)}

    def deal(game):
        p = next(x for x in game.players if x.faction != "moderator")
        c = db.query(cm.CastleGameCardInstance).filter_by(game_id=gid, state="in_deck").first()
        c.state, c.held_by_player_id = "in_hand", p.id
        db.add(cm.CastleActionLog(game_id=gid, turn_number=game.current_turn, user_id=None, user_name="t",
                                  action_type="draw_card", action_data={"faction": p.faction},
                                  sequence_number=1 + max([0, *[s for (s,) in db.query(cm.CastleActionLog.sequence_number)
                                                               .filter_by(game_id=gid)]])))
    for i in range(n):
        if i % 3 == 0:
            _command(db, gid, deal)
        elif i % 3 == 1:
            admin_api("POST", f"/games/{gid}/dice", json={"sides": 6, "count": 3})
        else:
            _command(db, gid, lambda g: setattr(g, "current_turn", g.current_turn + 1))
        seen[_last(db, gid)] = _view(db, gid)
    return seen


def _walk(film):
    """The state after each step, as the page works it out."""
    st, out = copy.deepcopy(film["start"]), {0: copy.deepcopy(film["start"])}
    for s in film["steps"]:
        for op in copy.deepcopy(s["ops"]):
            F._do(st, op)
        out[s["seq"]] = copy.deepcopy(st)
    return out


@pytest.mark.parametrize("code", CODES)
def test_nobody_gets_the_replay_before_the_game_is_over(new_game, admin_api, player_api, client, users, db, code):
    gid = new_game(code)["id"]
    assert client.get(f"/api/castle/games/{gid}/replay").status_code == 401
    readers = {"moderator": admin_api, "player": player_api("p1"), "observer": player_api("p7")}
    assert not any(p.user_id == users["p7"]["id"] for p in _game(db, gid).players)     # they only look on
    names = [n for (n,) in db.query(cm.CastleCard.name).join(
        cm.CastleGameCardInstance, cm.CastleGameCardInstance.card_id == cm.CastleCard.id)
        .filter(cm.CastleGameCardInstance.game_id == gid)]
    assert names

    def refused():
        for who, api in readers.items():
            r = api("GET", f"/games/{gid}/replay", ok=False)
            assert r.status_code == 409 and list(r.json()) == ["detail"], who
            assert not any(n in r.text for n in names), who
    refused()
    _command(db, gid, lambda g: setattr(g, "game_variables", {**g.game_variables, "castle_end_pending": {"why": "test"}}))
    refused()                                                 # its end waits for the moderator
    admin_api("POST", f"/games/{gid}/moderator/confirm-end")
    assert _game(db, gid).status == "completed"
    for who, api in readers.items():
        assert api("GET", f"/games/{gid}/replay").json()["steps"], who
    _command(db, gid, lambda g: setattr(g, "status", "active"))
    refused()                                                 # opened again: kept or not, no longer
    assert player_api("p1")("GET", "/games/999999/replay", ok=False).status_code == 404


def test_a_game_without_a_replay_does_not_offer_it_and_keeps_no_recipe(new_game, admin_api, db):
    code = next(c for c in ("pip", "vq", "cos") if c not in CODES)
    gid = new_game(code)["id"]
    _edit(admin_api, gid, x=1)
    _finish(db, gid)
    assert db.query(cm.CastleUndoStep).filter_by(game_id=gid).count() == 0
    assert admin_api("GET", f"/games/{gid}/replay", ok=False).status_code == 409


@pytest.mark.parametrize("code", CODES)
def test_every_state_is_the_one_the_game_went_through(new_game, admin_api, player_api, db, code):
    gid = new_game(code)["id"]
    seen = _play(db, gid, admin_api, 9)
    _finish(db, gid)
    end = _view(db, gid)
    film = player_api("p7")("GET", f"/games/{gid}/replay").json()
    assert film["leaps"] == 0 and film["patched"] == 0
    states = _walk(film)
    assert film["start"] == seen[min(seen)]
    # a command without a line of its own is told with the next one that has it
    told = [k for k in states if k]
    assert len(told) >= 5 and all(states[k] == seen[k] for k in told if k in seen and k != max(told))
    assert states[max(told)] == end
    # the dice tray leaves TM's free rolls to the journal line; they are told there
    assert any(s.get("dice") or any(e["action_type"] == "dice_roll" for e in s["log"]) for s in film["steps"])
    # every hand face up, whoever asks: each card held has its name
    held = [i for i, (state, by, _) in states[max(told)]["cards"].items() if state == "in_hand" and by]
    assert held and all(film["catalog"][str(film["cards"][i][0])]["name"] for i in held)


def test_nothing_of_the_game_is_written(new_game, admin_api, player_api, db):
    gid = new_game("tm")["id"]
    _play(db, gid, admin_api)
    _finish(db, gid)

    def rows():
        db.expire_all()
        g = db.get(cm.CastleGame, gid)
        return (state_document(db, g, times=True), g.state_version, str(g.completed_at), _last(db, gid),
                [db.query(t).filter_by(game_id=gid).count() for t in (cm.CastleUndoStep, cm.CastleSnapshot, cm.CastleActionLog)])
    before = rows()
    F._cache.clear()
    a = player_api("p2")("GET", f"/games/{gid}/replay").json()
    assert player_api("p2")("GET", f"/games/{gid}/replay").json() == a           # the second time, from memory
    assert rows() == before


def test_players_settings_and_the_seed_stay_out(new_game, admin_api, player_api, db):
    gid = new_game("tm")["id"]
    _command(db, gid, lambda g: setattr(g, "game_variables", {
        **g.game_variables, **{k: {"muslim": "zz-private-zz"} for k in spec_for("tm").private_gv_keys}}))
    _play(db, gid, admin_api)
    _finish(db, gid)
    text = player_api("p1")("GET", f"/games/{gid}/replay").text
    assert "zz-private-zz" not in text and "rng_revealed" not in text and "rng_committed" not in text
    for r in db.query(cm.CastleGameRng).filter_by(game_id=gid):
        assert bytes(r.seed).hex() not in text and r.commitment not in text


def test_an_old_game_without_recipes_is_told_by_its_snapshots_and_says_so(new_game, admin_api, db):
    gid = new_game("tm")["id"]
    seen = _play(db, gid, admin_api, 9)
    _finish(db, gid)
    end = _view(db, gid)
    snaps = [s for (s,) in db.query(cm.CastleSnapshot.command_seq).filter_by(game_id=gid).order_by(cm.CastleSnapshot.id)]
    assert len(snaps) >= 3                                    # the genesis one and one for each new turn
    # the older half without recipes: a leap to each snapshot, then play by play
    db.query(cm.CastleUndoStep).filter(cm.CastleUndoStep.game_id == gid, cm.CastleUndoStep.command_seq <= snaps[1]).delete()
    db.commit()
    film = F.build(db, _game(db, gid))
    assert film["leaps"] == 1 and film["steps"][0]["leap"] and not film["steps"][1].get("leap")
    states = _walk(film)
    assert all(states[k] == seen[k] for k in states if k in seen and k != max(states)) and states[max(states)] == end
    # none at all: only the snapshots
    db.query(cm.CastleUndoStep).filter_by(game_id=gid).delete()
    db.commit()
    film = F.build(db, _game(db, gid))
    assert film["leaps"] == len(film["steps"]) >= 2
    states = _walk(film)
    assert all(states[k] == seen[k] for k in snaps[1:]) and states[max(states)] == end
    # nor those
    db.query(cm.CastleSnapshot).filter_by(game_id=gid).delete()
    db.commit()
    with pytest.raises(F.Refused):
        F.build(db, _game(db, gid))


def test_a_game_changed_outside_its_record_is_put_right_at_the_snapshot(new_game, admin_api, db):
    gid = new_game("tm")["id"]
    _play(db, gid, admin_api, 3)
    g = _game(db, gid)
    g.game_variables = {**g.game_variables, "by_hand": 1}      # no command: castle/commands.py keeps a "resync"
    db.commit()
    seen = _play(db, gid, admin_api, 3)
    _finish(db, gid)
    film = F.build(db, _game(db, gid))
    states = _walk(film)
    assert film["patched"] >= 1 and states[max(states)] == _view(db, gid)
    assert all(states[k] == seen[k] for k in states if k in seen and k > min(seen) and k != max(states))


def test_what_the_moderator_undid_is_not_a_play(new_game, admin_api, db):
    gid = new_game("tm")["id"]
    _play(db, gid, admin_api, 3)
    kept = _last(db, gid)
    admin_api("POST", f"/games/{gid}/dice", json={"sides": 6, "count": 2, "comment": "the wrong roll"})
    wrong = _last(db, gid)
    admin_api("POST", f"/games/{gid}/moderator/undo", json={"to_seq": wrong})
    _finish(db, gid)
    film = F.build(db, _game(db, gid))
    seqs = [s["seq"] for s in film["steps"]]
    assert wrong not in seqs and any(e["action_type"] == "moderator_undo" for s in film["steps"] for e in s["log"])
    states = _walk(film)
    assert states[max(states)] == _view(db, gid)
    assert kept < wrong
