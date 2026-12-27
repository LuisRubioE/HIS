"""How many cards each player draws next turn, worked out by the server.

The browser used to work this out from the board and save it (tm-map.js
handFor/pushHand, ie-map.js cardsNextTurn/syncDerived), so browsers that
disagreed overwrote each other. The server now works it out the same way after
every write (castle/derived.py) and ignores what a browser sends for TM and IE.
PIP's are the server's already (deck_engine._pip_hand_size, at the deal).

TM, for next turn (8.3): the ruler's Charisma (bonus cards); Spain +1 for the
Kingdom of Aragon (+2 on turn 1); the Card Draw checks won without a roll
(Perpignan while fewer than 3 noble houses are loyal); the +1/-1 Card markers
on the power card and those the board implies. The rolled checks are made by
the server just before the deal (deck_engine._tm_card_draw), on top.

IE (4.1.1), only while the map is in use: Industry (3 / 4 from 3 / 5 from 6);
Stability (-1 at 0-1, +1 at 6, Russia also at 5); +1 for enough colonial keys
(Germany and France 4, UK 14); the Flashpoint markers on the player display
(1 or 1/2); UK +1 for a stable India it controls; Russia's Trans-Siberian
Railroad (completed side); France's City of Light at 4+; Master of the
Caucasus 1/2; the +1 / -1 / +1/2 card markers. Halves round up; never fewer
than 3.
"""
import json
import math
import os
import re
from typing import Dict, Optional

# ── TM ──────────────────────────────────────────────────────────────────────


def tm_hand_sizes(game) -> Dict[str, int]:
    from .deck_engine import (_TmBoard, _tm_card_checks, _tm_card_markers, _effective_ruler)
    from .tm_vp import PLAYERS
    turn = game.current_turn or 1
    nxt = turn + 1
    b = _TmBoard(game, turn)
    gv = game.game_variables or {}
    if not b.on and isinstance(gv.get("tm_markers"), list):
        # the map is always on now: read it even where the old switch was never set
        b.on = True
    out = {}
    for fac in PLAYERS:
        eff = _effective_ruler(game, fac) or {}
        n = int(eff.get("bonus_cards") or 0)
        if fac == "spain":
            n += 2 if nxt == 1 else 1
        n += sum(1 for c in _tm_card_checks(b, fac, nxt) if c.get("auto") and c.get("eligible"))
        n += _tm_card_markers(b, fac)
        out[fac] = max(0, n)
    return out


# ── IE ──────────────────────────────────────────────────────────────────────

IE_PLAYERS = ("germany", "uk", "france", "austria", "russia", "ottoman")
_FP_CARDS = {"fp_germany": 1, "fp_italy": 1, "fp_china_japan": 1, "fp_africa": 1, "fp_low_countries": 0.5,
             "fp_great_game": 0.5, "fp_balkans": 0.5, "fp_central_europe": 0.5, "fp_caucasus": 0.5, "fp_suez": 0.5}
_COLONIAL_CARD = {"germany": 4, "france": 4, "uk": 14}
_CARD_MARKERS = {"card_plus1": 1, "card_minus1": -1, "card_plus_half": 0.5}
_IE: Optional[dict] = None


def _ie_board() -> dict:
    global _IE
    if _IE is None:
        path = os.path.join(os.path.dirname(__file__), "..", "..", "..", "frontend", "castle", "static", "data", "ie-board.json")
        try:
            with open(path, encoding="utf-8") as f:
                d = json.load(f)
        except OSError:
            d = {}
        _IE = {"spaces": {s["id"]: s for s in d.get("spaces", []) if isinstance(s, dict) and s.get("id")},
               "pieces": d.get("pieces", {}), "initial": d.get("initialMarkers", [])}
    return _IE


def _ie_control_of(markers: list, sid: str) -> Optional[str]:
    """Who controls a map space (ie-map.js controlInfo, the 'who')."""
    if sid not in _ie_board()["spaces"]:
        return None
    return _ie_control_in(sid, [m for m in markers if m.get("space") == sid])


def _ie_controls(markers: list) -> dict:
    """{space: who controls it} for the whole map, the markers read once."""
    here: dict = {}
    for m in markers:
        here.setdefault(m.get("space"), []).append(m)
    return {sid: _ie_control_in(sid, here.get(sid) or []) for sid in _ie_board()["spaces"]}


def _ie_control_in(sid: str, here: list) -> Optional[str]:
    d = _ie_board()
    sp, pieces = d["spaces"][sid], d["pieces"]
    group = lambda m: (pieces.get(m.get("type")) or {}).get("group", "marker")
    ctl = next((m for m in here if group(m) == "influence" and (m.get("face") or 0) == 1), None) \
        or next((m for m in here if group(m) == "minor_control"), None)
    imp = next((m for m in here if group(m) == "imp"), None)
    if ctl:
        return (pieces.get(ctl.get("type")) or {}).get("power")
    if imp:
        return "egypt" if sp.get("egyptian") else (sp.get("owner") or (sp.get("nat") or [None])[0])
    if sp.get("home") != "minor":
        return sp.get("home")
    return sp.get("owner") or None


def ie_hand_size(markers: list, p: str) -> int:
    def track(t):
        m = next((x for x in markers if x.get("type") == t), None)
        k = re.search(r"\.(\d+)$", (m or {}).get("space") or "")
        return int(k.group(1)) if k else None

    total = 0.0
    ind = track(f"{p}_industry") or 0
    total += 5 if ind >= 6 else 4 if ind >= 3 else 3
    stab = track(f"{p}_stability")
    if stab is not None:
        total += -1 if stab <= 1 else (1 if (stab == 6 or (p == "russia" and stab == 5)) else 0)
    if p in _COLONIAL_CARD and (track(f"{p}_ckeys") or 0) >= _COLONIAL_CARD[p]:
        total += 1
    mine = [m for m in markers if (m.get("space") or "").startswith(f"pd.{p}.")]
    total += sum(_FP_CARDS[m.get("type")] for m in mine if m.get("type") in _FP_CARDS)
    if p == "uk" and any(m.get("type") in ("uk_india", "india_card") and not (m.get("face") or 0) for m in mine) \
            and _ie_control_of(markers, "india") == "uk":
        total += 1
    if p == "russia" and any(m.get("type") == "russia_tsrr" and m.get("face") == 1 for m in mine):
        total += 1
    if p == "france" and any(m.get("type") == "france_city_of_light" and (m.get("face") or 0) >= 4 for m in mine):
        total += 1
    if any(m.get("type") == "master_caucasus" for m in mine):
        total += 0.5
    total += sum(_CARD_MARKERS.get(m.get("type"), 0) for m in mine)
    return max(3, math.ceil(total - 1e-9))


def ie_hand_sizes(game) -> Dict[str, int]:
    gv = game.game_variables or {}
    ms = gv.get("ie_markers")
    if not (gv.get("ie_board") and isinstance(ms, list)):
        return {}          # no map in use: the hand sizes are set by hand
    if gv.get("great_war"):
        return {}          # frozen at 0 during the Great War
    markers = [m for m in ms if isinstance(m, dict)]
    return {p: ie_hand_size(markers, p) for p in IE_PLAYERS}


# ── refresh ─────────────────────────────────────────────────────────────────

def server_owned(game) -> bool:
    """Are this game's hand sizes worked out by the server (a browser's are
    then ignored)? TM once its map is in use; IE while its map is in use."""
    gv = game.game_variables or {}
    if game.game_type_code == "tm":
        return isinstance(gv.get("tm_markers"), list)
    if game.game_type_code == "ie":
        return bool(gv.get("ie_board")) and isinstance(gv.get("ie_markers"), list)
    return False


def refresh(db, game, user_id: Optional[int] = None, user_name: str = "system") -> Dict[str, int]:
    """Set each player's cards_next_turn to what the board gives (TM, IE with
    the map), and journal the changes. Returns the changes {faction: n}."""
    code = getattr(game, "game_type_code", None)
    if getattr(game, "status", None) not in ("active", None):
        return {}
    if code == "tm":
        gv = game.game_variables or {}
        if not isinstance(gv.get("tm_markers"), list):
            return {}      # the map was never opened: the set-up's hand sizes stand
        want = tm_hand_sizes(game)
    elif code == "ie":
        want = ie_hand_sizes(game)
    else:
        return {}
    if not want:
        return {}
    from . import models as m
    from .deck_engine import _log
    players = db.query(m.CastleGamePlayer).filter(m.CastleGamePlayer.game_id == game.id,
                                                   m.CastleGamePlayer.faction.in_(list(want))).all()
    new, old = {}, {}
    for p in players:
        v = want.get(p.faction)
        if v is not None and p.cards_next_turn != v:
            old[p.faction], new[p.faction] = p.cards_next_turn, v
            p.cards_next_turn = v
    if new:
        db.flush()
        _log(db, game.id, game.current_turn or 1, user_id, user_name, "hand_sizes_from_map",
             {"hand_sizes": new, "old_hand_sizes": old})
    return new
