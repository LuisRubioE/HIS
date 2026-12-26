"""TM: the shape of what a page sends (audit, 26 Dec 2026): pieces, answers to the panels and to the
events. A value of another type, or out of all measure, is refused (422) before the rules read it."""
from typing import Annotated, Any

from pydantic import AfterValidator

BIG = 2 ** 31                    # the widest number the database keeps
TEXT = 2000


def _plain(v: Any, deep: int = 0) -> Any:
    if v is None or isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        if not -BIG < v < BIG:
            raise ValueError("a number out of range")
        return v
    if isinstance(v, str):
        if len(v) > TEXT:
            raise ValueError("a text too long")
        return v
    if deep >= 6 or not isinstance(v, (list, dict)) or len(v) > 300:
        raise ValueError("not what this action takes")
    for x in (v if isinstance(v, list) else v.values()):
        _plain(x, deep + 1)
    if isinstance(v, dict):
        for k in v:
            _plain(k, deep + 1)
    return v


def _text(v: Any) -> bool:
    return isinstance(v, str) and 0 < len(v) <= 80


def check_picks(v: Any) -> list:
    """The pieces chosen: units of a class {cls, n}, or a leader or Nao {item: {kind, id}}."""
    if not isinstance(v, list) or len(v) > 100:
        raise ValueError("a list of the pieces chosen")
    for p in v:
        ok = isinstance(p, dict)
        if ok and p.get("cls") is not None:
            ok = _text(p["cls"]) and 3 <= len(p["cls"].split("|")) <= 4 and type(p.get("n")) is int and -1000 < p["n"] < 1000
        elif ok:
            it = p.get("item")
            ok = isinstance(it, dict) and _text(it.get("kind")) and _text(it.get("id"))
        if not ok:
            raise ValueError("each piece is a class of units with how many, or a leader or a Nao")
    return v


# The parts of an answer that have one shape in every panel and form
_PICKS = ("picks", "inside")
_TEXTS = ("to", "nid", "side", "option", "leader", "power", "target")
_NAMES = ("leaders", "colonies")
_ROWS = ("remove", "add", "ships")


def _choices(v: dict) -> dict:
    """The answers to an event's form: for each field, what was chosen or a list of it."""
    _plain(v)
    for x in v.values():
        if any(isinstance(y, (list, dict)) for y in (x if isinstance(x, list) else [x])):
            raise ValueError("each answer is what was chosen, or a list of it")
    return v


def _counts(v: dict) -> dict:
    """How many of each: {class or power: n}."""
    if not all(isinstance(k, str) and type(n) is int and 0 <= n < 1000 for k, n in v.items()):
        raise ValueError("how many of each")
    return v


def _plans(v: list) -> list:
    """The Spring deployments (10): [{power, origin, units: {class: n}, leaders, dest} | {power, skip}]."""
    _plain(v)
    for p in v:
        if not isinstance(p, dict) or any(p.get(k) is not None and not isinstance(p[k], str) for k in ("power", "origin", "dest")) \
                or not isinstance(p.get("units") or {}, dict) or not isinstance(p.get("leaders") or [], list) \
                or not all(_text(x) for x in p.get("leaders") or []):
            raise ValueError("a deployment: a power, from where, its units and leaders, and where to")
        _counts(p.get("units") or {})
    return v


def _losses(v: dict) -> dict:
    """The units lost by each power: {power: [{cls, n}]}."""
    _plain(v)
    for x in v.values():
        check_picks(x)
    return v


def check_answer(v: dict) -> dict:
    """An answer to the panel of a move or a battle (engagement.answer)."""
    _plain(v)
    for k in _PICKS:
        if v.get(k) is not None:
            check_picks(v[k])
    for k in _TEXTS:
        if v.get(k) is not None and not isinstance(v[k], str):
            raise ValueError(f"{k}: a text")
    for k in _NAMES:
        if v.get(k) is not None and not (isinstance(v[k], list) and all(isinstance(x, str) for x in v[k])):
            raise ValueError(f"{k}: a list of names")
    for k in _ROWS:
        if v.get(k) is not None and not (isinstance(v[k], list) and all(
                isinstance(x, dict) and all(isinstance(y, str) or type(y) is int for y in x.values()) and type(x.get("n", 0)) is int
                and all(isinstance(x.get(s, ""), str) for s in ("space", "cls", "power")) for x in v[k])):
            raise ValueError(f"{k}: a list of units")
    if v.get("choice") is not None and not (isinstance(v["choice"], dict) and all(type(x) is int for x in v["choice"].values())):
        raise ValueError("choice: how many of each")
    if v.get("keep") is not None and not (isinstance(v["keep"], list) and all(type(x) is int for x in v["keep"])):
        raise ValueError("keep: a list of numbers")
    return v


Plans = Annotated[list, AfterValidator(_plans)]
Picks = Annotated[list, AfterValidator(check_picks)]
Choices = Annotated[dict, AfterValidator(_choices)]
Counts = Annotated[dict, AfterValidator(_counts)]
Losses = Annotated[dict, AfterValidator(_losses)]
PanelAnswer = Annotated[dict, AfterValidator(check_answer)]
