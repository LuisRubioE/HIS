"""The author's Spanish cards: a picture for each one tm-board.js promises, and their own names in the dictionary."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "frontend" / "castle" / "static"


def test_a_spanish_picture_for_each_card_promised():
    n = int(re.search(r"const TM_CARDS_ES = (\d+);", (STATIC / "js" / "tm-board.js").read_text()).group(1))
    have = {p.stem for p in (STATIC / "img" / "tm-cards" / "es").glob("*.webp")}
    assert have == {f"TM-{i:03d}" for i in range(1, n + 1)}


def test_every_card_picture_goes_through_the_one_function():
    for p in (STATIC / "js").glob("*.js"):
        assert not re.search(r"static/img/tm-cards/\$\{(?!window)", p.read_text()), p.name


def test_the_author_s_names():
    es = json.loads((ROOT / "frontend" / "static" / "i18n" / "es" / "cards-tm.json").read_text())
    assert es["The Rise of France"] == "El auge de Francia" and es["Joanna la Beltraneja"] == "Juana la Beltraneja, reina"
    assert "(controlados y no asediados)" in es["Add any combination of 4 units – either cavalry or regulars - to Nasrid home spaces."]
