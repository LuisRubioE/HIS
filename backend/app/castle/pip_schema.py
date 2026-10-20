"""Shape checks for the PIP board state a client writes into game_variables.

The frontend panels always send these keys in one fixed shape; a client that
writes them by hand (the playtest agents, a stale build) can send another shape
that the server then silently ignores or, worse, crashes on later (a numeric
pip_card_markers once broke the Pope election with a 500). Writes that don't
match are refused with a message that says what the shape must be.
"""
from __future__ import annotations

MAJORS = ("seljuk", "byzantium", "hre", "normandy", "papacy")
MINORS = ("fatimids", "hungary", "poland", "venice", "kievan_rus")
REFORMS = ("simony", "celibacy", "authority", "monastic", "centralization", "conclaves")


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _per_major_lists(key: str, value, check_item) -> list[str]:
    if not isinstance(value, dict):
        return [f"{key} must be an object {{power: [...]}} keyed by major power"]
    errs = []
    for power, items in value.items():
        if power not in MAJORS:
            errs.append(f"{key}: unknown power '{power}' (one of {', '.join(MAJORS)})")
        elif not isinstance(items, list):
            errs.append(f"{key}.{power} must be a list")
        else:
            for i, item in enumerate(items):
                msg = check_item(item)
                if msg:
                    errs.append(f"{key}.{power}[{i}]: {msg}")
    return errs


def _card_marker(m):
    if not isinstance(m, dict) or m.get("sign") not in (1, -1):
        return "each card marker is {\"sign\": 1 or -1, \"note\": \"why\"}"
    if not isinstance(m.get("note", ""), str):
        return "note must be text"
    return None


def _vp_entry(e):
    if not isinstance(e, dict) or not isinstance(e.get("label"), str) or not _is_int(e.get("vp")):
        return "each VP entry is {\"label\": \"<what it is for>\", \"vp\": <integer>}"
    return None


def _dungeon_entry(e):
    if not isinstance(e, dict) or not isinstance(e.get("name"), str):
        return "each captive is the leader's map marker (an object with at least \"name\")"
    return None


def _minors(value) -> list[str]:
    if not isinstance(value, dict):
        return ["pip_minors must be an object {minor: {infl, control, resolved}}"]
    errs = []
    for minor, st in value.items():
        if minor not in MINORS:
            errs.append(f"pip_minors: unknown minor '{minor}' (one of {', '.join(MINORS)})")
            continue
        if not isinstance(st, dict):
            errs.append(f"pip_minors.{minor} must be an object {{infl, control, resolved}}")
            continue
        extra = set(st) - {"infl", "control", "resolved", "init"}
        if extra:
            errs.append(f"pip_minors.{minor}: unknown field(s) {sorted(extra)}; influence lives in 'infl'")
        infl = st.get("infl")
        if infl is not None and (not isinstance(infl, dict) or any(
                p not in MAJORS or not _is_int(n) or n < 0 for p, n in infl.items())):
            errs.append(f"pip_minors.{minor}.infl must be {{power: integer ≥ 0}}")
        if st.get("control") not in (None, *MAJORS):
            errs.append(f"pip_minors.{minor}.control must be a major power or null")
        if "resolved" in st and not isinstance(st["resolved"], bool):
            errs.append(f"pip_minors.{minor}.resolved must be true or false")
    return errs


def _reforms(value) -> list[str]:
    if not isinstance(value, dict):
        return ["pip_reforms must be an object {line: steps}"]
    errs = []
    for line, steps in value.items():
        if line not in REFORMS:
            errs.append(f"pip_reforms: unknown line '{line}' (one of {', '.join(REFORMS)})")
        elif not _is_int(steps) or not 0 <= steps <= 4:
            errs.append(f"pip_reforms.{line} must be an integer 0-4 (4 = complete)")
    return errs


STEMS = ("lotharingia", "franconia", "bavaria", "saxony", "swabia")
ARCHBISHOPS = ("cologne", "trier", "mainz", "salzburg", "magdeburg", "hamburg",
               "besancon", "milan", "aquileia", "ravenna")


def _stems(value) -> list[str]:
    if not isinstance(value, dict):
        return ["pip_stems must be an object {pos, arch, patr, rome, caliph}"]
    errs = []
    extra = set(value) - {"pos", "arch", "patr", "rome", "caliph"}
    if extra:
        errs.append(f"pip_stems: unknown field(s) {sorted(extra)}")
    for stem, n in (value.get("pos") or {}).items():
        if stem not in STEMS or not _is_int(n) or not 0 <= n <= 4:
            errs.append(f"pip_stems.pos: '{stem}' must be one of {', '.join(STEMS)} with 0 (Imperial) to 4 (Papal)")
    for a, st in (value.get("arch") or {}).items():
        if a not in ARCHBISHOPS:
            errs.append(f"pip_stems.arch: unknown archbishop '{a}' (one of {', '.join(ARCHBISHOPS)})")
        elif not isinstance(st, dict) or set(st) - {"papal", "committed"} or any(
                not isinstance(v, bool) for v in st.values()):
            errs.append(f"pip_stems.arch.{a} must be {{\"papal\": true/false, \"committed\": true/false}}")
    return errs


def validate(variables: dict) -> list[str]:
    """Return the shape errors in the pip_* keys of a game_variables write."""
    errs: list[str] = []
    for key, value in variables.items():
        if key == "pip_card_markers":
            errs += _per_major_lists(key, value, _card_marker)
        elif key == "pip_vp_store":
            errs += _per_major_lists(key, value, _vp_entry)
        elif key == "pip_dungeons":
            errs += _per_major_lists(key, value, _dungeon_entry)
        elif key == "pip_minors":
            errs += _minors(value)
        elif key == "pip_reforms":
            errs += _reforms(value)
        elif key == "pip_stems":
            errs += _stems(value)
        elif key == "pip_excom":
            if not _is_int(value) or not 0 <= value <= 12:
                errs.append("pip_excom is the excommunication VP counter, an integer 0-12")
    return errs
