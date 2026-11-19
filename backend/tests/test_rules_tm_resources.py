"""TM Winter rolls (18.3-18.8): the rules' decisions (castle/games/tm/resources.py),
checked against the logic as it stood inline in deck_engine, kept below."""
from app.castle.games.tm import resources as R

_FREE = {"lo": ["eliminated"] * 3, "5": ["arrives", "eliminated", "remains"],
         "7": ["arrives", "remains", "eliminated"], "hi": ["arrives"] * 3}
_PLUNDER = {"lo": ["eliminated"] * 3, "5": ["plundered", "remains", "arrives"],
            "7": ["plundered", "arrives", "remains"], "hi": ["arrives"] * 3}


def _row(t):
    return "lo" if t <= 4 else "5" if t <= 6 else "7" if t <= 8 else "hi"


def test_tables_match_the_old_logic_for_every_total():
    for total in range(-2, 20):
        assert R.ret_row(total) == _row(total)
        for subject in (False, True):
            for n in range(0, 4):
                assert R.naval_results(total, subject, n) == (_PLUNDER if subject else _FREE)[_row(total)][:n]
        assert R.caravan_outcome(total) == {"lo": "eliminated", "5": "remains", "7": "plundered", "hi": "choice"}[_row(total)]
        assert R.trade_gain("france_med", total) == (0 if total <= 7 else 1 if total <= 11 else 2)
        assert R.trade_gain("ragusa", total) == (0 if total <= 4 else 1 if total == 5 else 2)
        for k in ("france_ns", "mesta"):
            assert R.trade_gain(k, total) == (0 if total <= 9 else 1 if total <= 11 else 2)


def test_rule_18_order_for_each_player():
    items = [{"kind": "fleet", "actor": "spain", "done": None, "label": "Naos"},
             {"kind": "plague", "actor": "spain", "done": {"x": 1}, "label": "Plague"},
             {"kind": "disband", "actor": "spain", "done": None, "label": "Militia"},
             {"kind": "disband", "actor": "france", "done": None, "label": "Militia FR"}]
    assert R.first_due(items, items[0])["label"] == "Militia"      # not the Plague (done), not France's
    assert R.first_due(items, items[2]) is None
