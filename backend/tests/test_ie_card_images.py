"""The Imperial Elegy card pictures (frontend/castle/static/img/ie-cards), taken from the
official Vassal module by scripts/ie/ie_cards.py, as img/tm-cards for TM.

  - every card of the catalogue has its picture, or is listed as missing with the reason;
  - the mapping (scripts/ie/data/ie-card-images.json) matches each picture to its card by the
    printed number, and by the module's piece name where the module names the piece;
  - the page's list of cards without a picture (ie-shell.js IE_NO_PIC) is the mapping's.
"""
import json
import os
import re
import unicodedata

HERE = os.path.dirname(__file__)
ROOT = os.path.join(HERE, "..", "..")
STATIC = os.path.join(ROOT, "frontend", "castle", "static")
PICS = os.path.join(STATIC, "img", "ie-cards")
CATALOG = json.load(open(os.path.join(HERE, "data_ie_catalog.json"), encoding="utf-8"))["cards"]
BY_ID = {c["card_natural_id"]: c for c in CATALOG}
MAPPING = json.load(open(os.path.join(ROOT, "scripts", "ie", "data", "ie-card-images.json"), encoding="utf-8"))
SHELL = open(os.path.join(STATIC, "js", "ie-shell.js"), encoding="utf-8").read()

# the module's misspelt piece names (scripts/ie/ie_cards.py NAME_FIX), checked on the pictures
NAME_FIX = {"power projection": "influence of sea power", "power keg": "powder keg", "dreadnaught": "dreadnought",
            "prussian military tradidtion": "prussian military tradition", "city of lights": "city of light"}
POWER = {"GE": "germany", "UK": "uk", "FR": "france", "AU": "austria", "RU": "russia", "OT": "ottoman"}


def norm(s):
    s = unicodedata.normalize("NFKD", s.replace("’", "'")).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]+", " ", s)).strip()
    s = re.sub(r"^the ", "", s)
    return NAME_FIX.get(s, s)


def test_every_card_has_its_picture_or_a_reason():
    cards, missing = MAPPING["cards"], MAPPING["missing"]
    assert len(CATALOG) == 171
    assert set(cards) | set(missing) == set(BY_ID)
    assert not set(cards) & set(missing)
    assert set(missing) == {"IE-082", "IE-222"}
    assert all(len(why) > 20 for why in missing.values())
    files = {f for f in os.listdir(PICS) if f.endswith(".webp")}
    # the two the module lacks are made from its own cards (scripts/ie/recreate_missing.py)
    assert set(MAPPING["recreated"]) == set(missing)
    assert files == {f"{nid}.webp" for nid in set(cards) | set(MAPPING["recreated"])}, "a picture without its card, or a card without its file"


def test_the_pictures_are_small_webps():
    total = 0
    for nid in list(MAPPING["cards"]) + list(MAPPING["recreated"]):
        path = os.path.join(PICS, f"{nid}.webp")
        head = open(path, "rb").read(16)
        assert head[:4] == b"RIFF" and head[8:12] == b"WEBP", nid
        size = os.path.getsize(path)
        assert 3_000 < size < 80_000, (nid, size)
        total += size
    assert total < 6_000_000


def test_each_picture_is_its_card_by_number_and_name():
    for nid, row in MAPPING["cards"].items():
        c, n, pic = BY_ID[nid], int(nid[3:]), row["vassal_image"]
        assert row["name"] == c["name"], nid
        if c["deck_type"] == "main" and c["card_type"] == "home":
            m = re.fullmatch(r"Home Card (\d+) ([A-Z]{2})\.png", pic)
            assert m and int(m.group(1)) == n and POWER[m.group(2)] == c["home_card_faction"], nid
            assert norm(row["vassal_piece"]) == norm(c["name"]), nid
        elif c["deck_type"] == "main":
            assert pic == f"Action Card {n}_result.jpg", nid
            assert norm(row["vassal_piece"]) == norm(c["name"]), nid
        elif c["deck_type"] == "ng":
            m = re.fullmatch(r"Card ([A-Z]{2}) Objective (\d+)\.png", pic)
            assert m and int(m.group(2)) == n - 200 and POWER[m.group(1)] == c["home_card_faction"], nid
        else:
            assert c["deck_type"] == "gw" and pic == f"Great War Card {n - 300}.png", nid
    # one picture, one card
    pics = [r["vassal_image"] for r in MAPPING["cards"].values()]
    assert len(pics) == len(set(pics))


def test_the_page_knows_which_cards_have_no_picture():
    m = re.search(r"const IE_NO_PIC = new Set\(\[([^\]]*)\]\)", SHELL)
    assert m, "ie-shell.js IE_NO_PIC"
    assert set(re.findall(r"'(IE-\d{3})'", m.group(1))) == set(MAPPING["missing"]) - set(MAPPING["recreated"])
    # ieCardPic's ranges cover exactly the catalogue's numbers
    nums = sorted(int(n[3:]) for n in BY_ID)
    assert [n for n in nums if n <= 112] == list(range(1, 113))
    assert [n for n in nums if 200 < n < 300] == list(range(201, 250))
    assert [n for n in nums if n > 300] == list(range(301, 311))
    assert "(n >= 1 && n <= 112) || (n >= 201 && n <= 249) || (n >= 301 && n <= 310)" in SHELL
