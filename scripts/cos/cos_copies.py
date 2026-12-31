"""The copies of a Castles of Sand counter, told by eye (31 Dec 2026): the printed sheets are not cut alike, so
the likeness of two pictures (cos_tts_setup.lookalikes) misses some, and the module has more of a few than
the sheets. Where the two differ, the module is right (Daniel Hartsig, 24 and 31 Dec 2026)."""

# more in the module than on the sheets: {counter: (its last copy on the sheets, the numbers of the new ones)}
EXTRA = {
    "a1-016": ("a1-016", [3, 4]),        # a1-015 and a1-016
    "b1-122": ("b1-125", [5, 6]),        # the Byzantine heavy infantry of Anatolia: four on the sheets, six
    "b1-177": ("b1-177", [2]),
    "b1-185": ("b1-187", [4]),
    "b1-203": ("b1-203", [2, 3]),
    "b1-232": ("b1-232", [2]),
    "c1-06": ("c1-06", [2]),
    "c1-55": ("c1-55", [2]),
    "c1-57": ("c1-57", [2]),
    "c1-84": ("c1-90", list(range(9, 16))),   # c1-83 to c1-90 are eight; the module has fifteen merchants
}


def _r(g, a, b):
    return [f"{g}-{i}" for i in range(a, b + 1)]


# the copies of a counter of the module's reserve, on the sheets or added
REPEATS = {
    "b1-110": _r("b1", 111, 119), "b1-122": ["b1-122-6"], "b1-126": _r("b1", 127, 128), "b1-134": _r("b1", 135, 138),
    "b1-139": _r("b1", 140, 142), "b1-152": _r("b1", 153, 159), "b1-164": _r("b1", 165, 170), "b1-177": ["b1-177-2"],
    "b1-180": _r("b1", 181, 184), "b1-185": ["b1-187", "b1-185-4"], "b1-188": _r("b1", 189, 191),
    "b1-196": _r("b1", 197, 202), "b1-203": ["b1-203-2", "b1-203-3"], "b1-215": _r("b1", 216, 219),
    "b1-229": _r("b1", 230, 231), "b1-232": ["b1-232-2"], "c1-55": ["c1-55-2"],
}

# taken by the nobles of 1110 (cos_tts_nobles.py): never placed in the reserve
NOBLES = {"b1-123", "b1-124", "b1-125", "b1-122-5", "b1-182", "b1-186"}
