"""TM land connections checked by eye against the printed board: the three the
map review corrected (two solid lines the data lacked, one road it had that the
board does not print)."""
from app.castle.games.tm import engagement as E


def test_palos_and_seville_are_joined_by_a_road():
    assert "seville" in E.neighbours("palos") and "palos" in E.neighbours("seville")


def test_braga_and_braganza_are_joined_by_a_road():
    assert "braganza" in E.neighbours("braga") and "braga" in E.neighbours("braganza")


def test_lerida_and_tarragona_are_not_adjacent():
    """The curve that reaches Tarragona leaves from Zaragoza, not from Lérida."""
    assert "tarragona" not in E.neighbours("lerida") and "lerida" not in E.neighbours("tarragona")
    assert "tarragona" in E.neighbours("zaragoza")
