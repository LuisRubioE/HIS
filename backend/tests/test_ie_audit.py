"""IE-1 exit test (design section 7): a whole game of three turns played by the audit
bot (tests/ie_audit.py) through the players' routes, the sequence in "enforce",
with no deadlock, no menu option refused (the builds of IE-2a, the moves of IE-4 and the wars
of IE-5 too), no illegal play accepted and no hand in the public sequence."""
import hashlib
import itertools
import random

import pytest

from app.castle import rng as RNG
from tests import ie_audit
from tests.seeding import FACTIONS

SEED_TAG = "ie-audit-1"


@pytest.fixture(autouse=True)
def _fixed_dice(monkeypatch):
    """The server's dice from fixed seeds: the bot's random source was fixed already, but each
    game's seed came from `secrets`, so the counts asserted below (a naval move, five builds)
    held in some runs and not in others (23 Dec 2026: 2 failures in 4 runs on the same commit)."""
    n = itertools.count()
    monkeypatch.setattr(RNG, "new_seed",
                        lambda: hashlib.sha256(f"{SEED_TAG}:{next(n)}".encode()).digest()[:RNG.SEED_BYTES])


def test_the_bot_plays_three_turns_with_no_finding(client, users):
    seat = {f: f"p{i + 1}" for i, f in enumerate(FACTIONS["ie"])}

    def api(who, method, path, **kw):
        return client.request(method, f"/api/castle{path}",
                              headers={"Authorization": f"Bearer {users[who]['token']}"}, **kw)

    gid = ie_audit.new_game(api, users, seat, name="ie audit pytest")
    findings: list = []
    stats = ie_audit.play(api, gid, 3, random.Random(7), findings, seat, war_rate=0.25)
    assert findings == []
    assert stats["to"] == stats["from"] + 3
    assert stats.get("play:ok", 0) > 20 and stats.get("probes", 0) > 0
    assert stats.get("tray", 0) == 3                       # the dice tray read at each turn's end, dice only
    assert stats.get("loc_views", 0) == 3            # IE-3: the LoC view on every turn
    # IE-2b: the influence actions, taken from the menu and probed when refused
    assert sum(v for k, v in stats.items() if k.startswith("influence:")) > 5
    assert stats.get("influence_probes", 0) > 0
    # IE-2a: it builds from the menu and the map's panel, and probes what they refuse
    assert stats.get("builds", 0) > 5 and stats.get("build_probes", 0) > 0
    # IE-8: the VP view on every turn, no secret National Goal in it; the moderator's apply
    # refused while one is secret (from turn 1's draw on)
    assert stats.get("vp_views", 0) == 3 and stats.get("vp_apply:refused", 0) == 3
    # IE-6: the End Phase's choices (Metternich's Legacy on turn 1, the ports, the excess armies...)
    # answered from the menu, a wrong answer refused first
    assert sum(v for k, v in stats.items() if k.startswith("choice:")) >= 1, dict(stats)
    # IE-4: it moves (by land and by sea) to the places the map lights up, probes the ones it
    # refuses, and pacifies
    assert stats.get("move:redeploy", 0) > 0 and stats.get("move:naval_move", 0) > 0
    assert stats.get("move_probes", 0) > 0 and stats.get("pacify", 0) > 0
    # the map's one place panel (GET /ie/place/actions) read as the page reads it, each part its own route's
    assert stats.get("panel_reads", 0) > 0
    # IE-5a/5c: wars declared from the war panel (a target it refuses probed first), their
    # choices answered with the cards it offers, the maneuver played on IE-5b's path, the peace.
    # How far a war gets depends on the deal (the game's dice follow the database), so only the
    # declaration and its first choices are asked for here; test_ie_war.py plays each step
    assert stats.get("wars", 0) >= 1 and stats.get("war_probes", 0) >= 1, dict(stats)
    assert sum(v for k, v in stats.items() if k.startswith("war_choice:")) >= 1, dict(stats)
    # 5.7 and 33.3 (free_edit.py, national.py): a player's hand edit of an influence marker refused
    # in enforce; the Third Republic's free CP offered at the End Phase's Alliance Resolution, answered
    assert stats.get("hand_edit_probes", 0) >= 2, dict(stats)
    assert stats.get("third_republic", 0) == 1 and stats.get("choice:nat_tr_cp", 0) >= 1, dict(stats)


def test_the_bot_detonates_the_great_war_and_plays_a_gw_turn_with_no_finding(client, users):
    """IE-7: the Great War forced (detonated from the Great War box), the Outbreak's choices
    answered from the GW panel (a wrong answer refused first), GW turn 0's Maneuver Step played
    with IE-5b's war actions and the GW actions, its Winter, up to GW turn 1: no finding."""
    seat = {f: f"p{i + 1}" for i, f in enumerate(FACTIONS["ie"])}

    def api(who, method, path, **kw):
        return client.request(method, f"/api/castle{path}",
                              headers={"Authorization": f"Bearer {users[who]['token']}"}, **kw)

    gid = ie_audit.new_game(api, users, seat, name="ie audit gw pytest")
    findings: list = []
    stats = ie_audit.play(api, gid, 0, random.Random(5), findings, seat, max_steps=600, gw_turns=1)
    assert findings == [], findings
    assert stats.get("gw_turns") == 1 or stats.get("gw_over"), stats
    assert sum(v for k, v in stats.items() if k.startswith("choice:gw_")) >= 1, stats
    assert sum(v for k, v in stats.items() if k.startswith("war:")) >= 3, stats
    assert stats.get("gw_views", 0) >= 2, stats
