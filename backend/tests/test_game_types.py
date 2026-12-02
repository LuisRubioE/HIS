"""castle/game_types.py: the registry stays in step with the rest of CASTLE."""
import inspect
import re

from app.castle import game_types, schemas
from app.castle.routers import games as games_router


def test_every_game_type_has_an_entry():
    # The game types create_game knows (its per-game default tables).
    src = inspect.getsource(games_router.create_game)
    known = set(re.findall(r'"(vq|tm|ie|pip|[a-z]{2,4})": \{', src)) & {"vq", "tm", "ie", "pip", "cos"}
    assert known == {"vq", "tm", "ie", "pip", "cos"}
    assert known <= set(game_types.GAME_TYPES)


def test_private_keys_match_the_scrub():
    gv = {k: "secret" for k in game_types.all_private_gv_keys()}
    gv["public"] = 1
    assert schemas._scrub_game_variables(gv) == {"public": 1}


def test_unknown_type_falls_back():
    spec = game_types.spec_for("zz")
    assert "games.update_variables" in spec.free_edit_verbs and not spec.retired


def test_every_separated_phase_names_its_rules_module():
    """A phase whose rules have been separated names a module that exists
    (docs/CASTLE_FASE1_DISENO.md, 7.1)."""
    import importlib
    from app.castle.game_types import GAME_TYPES
    for code, spec in GAME_TYPES.items():
        if spec.retired:
            continue
        for ph in spec.phases:
            if ph.rules:
                importlib.import_module("app." + ph.rules)
    assert any(ph.rules for ph in GAME_TYPES["tm"].phases)
