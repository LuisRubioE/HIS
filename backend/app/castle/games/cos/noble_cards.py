"""Castles of Sand: the real cards on the Noble boards, and the hands of the powers
that no player holds.

Daniel Hartsig, 30 Dec 2026: "Each "slot" for a Noble has cards played into it: the
initial Noble card with its Political, Strategic and Tactical stats. They may then have
Royal, Office, and Title cards assigned to them, as well as event cards such as marriages
or Holy Lance" and "All Minor Power Nobles need to be accessible, as cards from the deck
are played to them and they have their own hands of Faction and Title cards".

A slot (nobles.py) and each of its adjustments may carry ``inst``, the card itself:

  noble, faction and title cards on a board are in the state "on_noble";
  an event on a noble is "in_play", so that it is also in Ongoing Events with its timer.

The hand of a power without a player is open: game_variables.cos["npp_hands"] =
{power: [{"id", "name", "deck", "text"}]}, its cards in the state "npp_hand". A minor power has a
Head and a Regent, a major nobody plays its six faction cards; both get their titles.

What the rulebook (v20270101) says of the cards is done with them, the rest is by hand:
  a Noble has one Faction card: a Royal or an Office played on it sends the one it had
  back to the hand; a disbanded noble's card is shuffled into its draw deck, its
  faction and title cards go back to their owner's hand and its other cards are discarded
  (Personalities, Noble). Its units and its econ stay where they are for the players to place.
"""
import json
import os
from functools import lru_cache
from typing import Dict, List, Optional, Tuple

from ... import models
from . import board as BOARD
from . import decks as DECKS
from . import nobles as NOBLES
from . import relations as RELATIONS
from . import setup as COS
from . import timers as TIMERS
from . import year as YEAR

ON, NPP = "on_noble", "npp_hand"
OPS = ("play", "take", "disband", "move", "draw", "give", "return", "setup")
HOLY = "holy"                                    # the board of the Holy Warriors' nobles
_SETUP = os.path.join(os.path.dirname(__file__), "setup_1110_nobles.json")


def kind(card) -> str:
    """noble | royal | office | title | event"""
    if card.deck_type in DECKS.NOBLE_DECKS or card.name.startswith("Tony of Falworth"):    # a bonus noble of the Titles
        return "noble"
    if card.deck_type == "title":
        return "title"
    if card.deck_type == "faction":
        return "royal" if card.name.startswith("Faction") else "office"
    return "event"


def _label(power: Optional[str]) -> str:
    return COS.LABELS.get(power) or RELATIONS.LABELS.get(power) or (power or "?")


def _power(board: str) -> Optional[str]:
    """The power of a Noble board; None for the shared one and the Holy Warriors'."""
    p = board[len("nobles-"):]
    return p if p in COS.ORDER or p in RELATIONS.MINORS else None


def _inst(db, game, iid):
    i = db.get(models.CastleGameCardInstance, iid) if isinstance(iid, int) else None
    if i is None or i.game_id != game.id:
        raise ValueError("No such card in this game")
    return i


def _hands(gv: dict) -> Dict[str, list]:
    return gv.setdefault("cos", {}).setdefault("npp_hands", {})


def _drop_from_hands(gv: dict, iid: int) -> None:
    for p, cards in _hands(gv).items():
        cards[:] = [c for c in cards if c["id"] != iid]


def _text(inst) -> dict:
    """What the card says beyond its name, for the page (a title, an event; the rest say it all in the name)."""
    return {"text": inst.card.description} if kind(inst.card) in ("title", "event") and inst.card.description else {}


def _to_npp(gv: dict, inst, power: str) -> None:
    _drop_from_hands(gv, inst.id)
    inst.state, inst.held_by_player_id, inst.draw_order = NPP, None, None
    _hands(gv).setdefault(power, []).append({"id": inst.id, "name": inst.card.name, "deck": inst.deck_type, **_text(inst)})


def _to_hand(db, game, gv: dict, inst, power: str) -> None:
    """The card to the hand of a power: its player's, or its open hand."""
    player = DECKS._players(game).get(power)
    if player is None:
        _to_npp(gv, inst, power)
    else:
        _drop_from_hands(gv, inst.id)
        DECKS._to_hand(inst, player)


def _to_deck(db, game, inst) -> None:
    inst.state, inst.held_by_player_id, inst.draw_order = "in_deck", None, None
    db.flush()
    DECKS.shuffle(db, game, inst.deck_type, why=f"{inst.card.name} back into the {inst.deck_type} deck")


def _to_discard(inst) -> None:
    unique = inst.deck_type in DECKS.EVENT_DECKS and DECKS.rarity(inst.card)["rarity"] == "Unique"
    inst.state, inst.held_by_player_id = "removed" if unique else "discarded", None


def deal_npp_hands(db, game, gv: dict) -> List[str]:
    """The open hands: a Head and a Regent for each minor power, and the six faction
    cards of each major nobody plays. Cards that are elsewhere stay there."""
    if "npp_hands" in gv.get("cos", {}):
        return []
    hands = _hands(gv)
    deck = sorted((i for i in DECKS._insts(db, game, deck_type="faction", state="in_deck") if not i.card.is_home_card),
                  key=lambda i: i.card.card_natural_id or "")
    for name in ("Faction Head", "Faction Regent"):
        left = [i for i in deck if i.card.name.startswith(name)]
        for p, inst in zip(RELATIONS.MINORS, left):
            _to_npp(gv, inst, p)
    seated = DECKS._players(game)
    empty = [p for p in COS.ORDER if p not in seated]
    if empty:
        have = {i.card_id: i for i in DECKS._insts(db, game, deck_type="faction")}
        for card in db.query(models.CastleCard).filter_by(game_type_code="cos", deck_type="faction", is_home_card=True) \
                .order_by(models.CastleCard.card_natural_id):
            if card.home_card_faction not in empty or card.id in have:
                continue
            inst = models.CastleGameCardInstance(game_id=game.id, card_id=card.id, deck_type="faction", state=NPP,
                                                 turn_entered=game.current_turn or 1)
            db.add(inst)
            db.flush()
            _to_npp(gv, inst, card.home_card_faction)
    db.flush()
    return [f"The hands of the powers without a player are open on their Noble boards: {', '.join(_label(p) for p in hands)}"]


def tidy(db, game) -> bool:
    """After any write: an open hand goes to the player who now holds the power, and a card
    that left its noble by another way (the moderator, Ongoing Events) leaves the slot too."""
    import copy
    was = game.game_variables or {}
    if not isinstance(was.get("cos"), dict):
        return False
    gv = {**was, "cos": {**was["cos"]}}          # only what may change here is copied: it runs after every write
    if "npp_hands" in gv["cos"]:
        gv["cos"]["npp_hands"] = copy.deepcopy(gv["cos"]["npp_hands"])
    if NOBLES.KEY in gv:
        gv[NOBLES.KEY] = copy.deepcopy(gv[NOBLES.KEY])
    if game.status == "active" and "npp_hands" not in gv["cos"]:
        deal_npp_hands(db, game, gv)
    seated = DECKS._players(game)
    for p in [p for p in _hands(gv) if p in seated]:
        for c in _hands(gv).pop(p):
            inst = db.get(models.CastleGameCardInstance, c["id"])
            if inst is not None and inst.state == NPP:
                DECKS._to_hand(inst, seated[p])
    ids = [c["id"] for cs in _hands(gv).values() for c in cs]
    slots = [s for b in NOBLES.state(gv).values() for s in b.values()]
    ids += [x["inst"] for s in slots for x in [s] + (s.get("mods") or []) if x.get("inst")]
    if ids:
        there = {i.id: i.state for i in db.query(models.CastleGameCardInstance).filter(
            models.CastleGameCardInstance.game_id == game.id, models.CastleGameCardInstance.id.in_(ids))}
        for cs in _hands(gv).values():
            cs[:] = [c for c in cs if there.get(c["id"]) == NPP]
        for s in slots:
            s["mods"] = [m for m in s.get("mods") or [] if not m.get("inst") or there.get(m["inst"]) in (ON, "in_play")]
            if s.get("inst") and there.get(s["inst"]) != ON:
                s.pop("inst")                    # the card is elsewhere: the noble stays, as one written by hand
    if gv == was:
        return False
    game.game_variables = gv
    return True


# ── the slots ────────────────────────────────────────────────────────────────

def _slot(gv: dict, board, n) -> dict:
    geo = NOBLES.boards()
    if board not in geo:
        raise ValueError(f"No Noble board {board!r}")
    cur = (NOBLES.state(gv).get(board) or {}).get(str(n))
    if not cur:
        raise ValueError(f"{geo[board]['name']}, slot {n} is empty")
    return cur


def _free(gv: dict, board, n=None) -> int:
    geo = NOBLES.boards()
    if board not in geo:
        raise ValueError(f"No Noble board {board!r}")
    taken = NOBLES.state(gv).get(board) or {}
    if n is None:
        n = next((k for k in range(1, geo[board]["slots"] + 1) if str(k) not in taken), None)
        if n is None:
            raise ValueError(f"No free slot on {geo[board]['name']}")
    if not isinstance(n, int) or not 1 <= n <= geo[board]["slots"]:
        raise ValueError(f"No slot {n!r} on {geo[board]['name']}")
    if str(n) in taken:
        raise ValueError(f"{geo[board]['name']}, slot {n} holds {taken[str(n)]['name']}")
    return n


def _where(board: str, n) -> str:
    return f"{NOBLES.boards()[board]['name']}, slot {n}"


def _seat(gv: dict, inst, board: str, n: Optional[int]) -> int:
    n = _free(gv, board, n)
    _drop_from_hands(gv, inst.id)
    inst.state, inst.held_by_player_id, inst.draw_order = ON, None, None
    gv.setdefault(NOBLES.KEY, {}).setdefault(board, {})[str(n)] = {
        "name": inst.card.name, "base": NOBLES.parse_stats(inst.card.name), "owner": None, "mods": [], "note": "",
        "inst": inst.id}
    return n


def _delta(card) -> dict:
    """What a card adds to its noble, from its name: "Marshall (S+1 T+1)" → S 1, T 1."""
    import re
    m = re.search(r"\(([^)]*)\)\s*$", card.name)
    got = {k: int(v) for k, v in re.findall(r"([PST])\s*([+-]\d+)", m.group(1))} if m else {}
    if not got and card.deck_type in ("faction", "title"):
        got = {k: int(v) for k, v in re.findall(r"\b([PST])\s*([+-]\d+)", card.description or "")}
    # an event says it in its "While assigned" line, when it is nothing but stats: "P +2 S +1", "P: -1"
    m = None if got else re.search(r"While assigned:\s*\n((?:\s*[PST]:?\s*[+-]\d+)+)\s*(?:\n|$)", card.description or "")
    if m:
        got = {k: int(v) for k, v in re.findall(r"([PST]):?\s*([+-]\d+)", m.group(1))}
    return {k: got.get(k, 0) for k in NOBLES.STATS}


def _assign(db, game, gv: dict, inst, board: str, n: int) -> List[str]:
    """A card onto a noble; the Faction card it had goes back to the hand."""
    cur, k, lines = _slot(gv, board, n), kind(inst.card), []
    if len(cur["mods"]) >= 12:
        raise ValueError("12 cards at most on a noble")
    power = _power(board) or cur.get("owner")
    if k in ("royal", "office"):
        for old in [m for m in cur["mods"] if m.get("kind") in ("royal", "office")]:
            lines += _off(db, game, gv, board, cur, old, None)
        if inst.card.is_home_card:
            power = inst.card.home_card_faction
    _drop_from_hands(gv, inst.id)
    inst.state = "in_play" if k == "event" else ON
    inst.draw_order = None
    inst.held_by_player_id = getattr(DECKS._players(game).get(power), "id", None) if k == "event" else None
    cur["mods"].append({"name": inst.card.name, "d": _delta(inst.card), "inst": inst.id, "kind": k, "power": power,
                        **_text(inst)})
    if k == "event":
        lines += TIMERS.start(gv, inst)
    return [f"{inst.card.name} on {cur['name']} ({_where(board, n)})"] + lines


def _off(db, game, gv: dict, board: str, slot: dict, mod: dict, to: Optional[str]) -> List[str]:
    """A card off its noble: Faction and title cards to their owner's hand, others
    discarded, or where ``to`` says ("deck", "discard")."""
    slot["mods"].remove(mod)
    if not mod.get("inst"):
        return [f"{mod['name']} taken off {slot['name']}"]
    inst = _inst(db, game, mod["inst"])
    owner = inst.card.home_card_faction if inst.card.is_home_card else mod.get("power") or _power(board)
    if to == "deck" and not inst.card.is_home_card:
        _to_deck(db, game, inst)
        return [f"{mod['name']} back into its deck"]
    if mod.get("kind") == "event" or to == "discard" and not inst.card.is_home_card or not owner:
        _to_discard(inst)
        return [f"{mod['name']} discarded"]
    _to_hand(db, game, gv, inst, owner)
    return [f"{mod['name']} back to the hand of {_label(owner)}"]


def _pieces_in(gv: dict, board: str, n: int) -> List[dict]:
    return [m for m in BOARD.state(gv)["pieces"] if m["b"] == board and NOBLES.slot_at(board, m["x"], m["y"]) == n]


def _corner(n: int) -> Tuple[float, float]:
    return ((n - 1) % NOBLES.COLS) * NOBLES.SLOT_W, ((n - 1) // NOBLES.COLS) * NOBLES.SLOT_H


def apply(db, game, gv: dict, op: dict, player: Optional[str]) -> List[str]:
    """One operation with real cards on ``gv`` (a copy); returns its journal lines.

      {"op": "play", "card": id, "board": b, "slot": n}    from the player's hand ("pay": True takes its
                                                           cost off his CP), an open hand or Ongoing
                                                           Events: a noble into a slot (the first free one when
                                                           none is given), any other card onto the noble there
      {"op": "take", "board": b, "slot": n, "k": i, "to": None | "deck" | "discard"}
      {"op": "disband", "board": b, "slot": n}
      {"op": "move", "board": b, "slot": n, "to_board": b2, "to_slot": n2 | None}   with its cards and pieces
      {"op": "draw", "deck": d, "board": b}                a noble into a slot; a title to the power's open hand
      {"op": "give", "card": id, "power": p}               a title from the player's hand to a power's open hand
      {"op": "return", "card": id}                         a title of an open hand back into its deck
      {"op": "setup"}                                      the 1110 nobles, while no board has any
    """
    what, b, n = op.get("op"), op.get("board"), op.get("slot")
    seated = DECKS._players(game)
    if what == "play":
        inst = _inst(db, game, op.get("card"))
        if op.get("pay") and inst.state == "in_hand" and player:         # a Response's cost, "costs 2 CP" on the card
            cost, cp = -min(0, int(inst.card.ops_value or 0)), gv["cos"].setdefault("cp", {})
            if cost > int(cp.get(player, 0)):
                raise ValueError(f"{inst.card.name} costs {cost} CP and {_label(player)} has {cp.get(player, 0)}")
            if cost:
                paid = {**op, "pay": False}
                lines = apply(db, game, gv, paid, player)
                cp[player] = int(cp.get(player, 0)) - cost
                return lines + [f"{cost} CP paid, {cp[player]} left"]
        ongoing = inst.state == "in_play" and kind(inst.card) == "event"
        if inst.state == "in_hand":
            holder = next((p for p, s in seated.items() if s.id == inst.held_by_player_id), None)
            if not holder or holder != player:
                raise ValueError("That card is not in your hand")
            if inst.id in (((gv.get("cos") or {}).get("offers") or {}).get(holder) or []):
                raise ValueError("Make your opening choice first: this is one of its two cards")
        elif inst.state != NPP and not ongoing:
            raise ValueError("That card is not in a hand")
        if kind(inst.card) == "noble":
            n = _seat(gv, inst, b, n)
            return [f"{inst.card.name} takes {_where(b, n)}"]
        _slot(gv, b, n)
        if inst.state == "in_hand" and kind(inst.card) == "event":       # the others may neutralize it
            YEAR.response_played(gv, DECKS.brief(inst), player, list(seated))
        if ongoing:                              # already with another noble: it changes hands
            for bb, ss in NOBLES.state(gv).items():
                for s in ss.values():
                    s["mods"] = [m for m in s["mods"] if m.get("inst") != inst.id]
        return _assign(db, game, gv, inst, b, n)
    if what == "take":
        cur, k = _slot(gv, b, n), op.get("k")
        if not isinstance(k, int) or not 0 <= k < len(cur["mods"]):
            raise ValueError("No such card on that noble")
        if op.get("to") not in (None, "deck", "discard"):
            raise ValueError("Back to the hand, to the deck or to the discard pile")
        return _off(db, game, gv, b, cur, cur["mods"][k], op.get("to"))
    if what == "disband":
        cur, lines = _slot(gv, b, n), []
        for m in list(cur["mods"]):
            lines += _off(db, game, gv, b, cur, m, None)
        if cur.get("inst"):
            inst = _inst(db, game, cur["inst"])
            _to_deck(db, game, inst)
            lines.insert(0, f"its card shuffled into the {DECKS.DECK_LABELS[inst.deck_type]} deck")
        gv[NOBLES.KEY][b].pop(str(n))
        left = len(_pieces_in(gv, b, n))
        if left:
            lines.append(f"its {left} pieces are still in the slot, to place by hand")
        return [f"{cur['name']} disbanded ({_where(b, n)})" + (": " + "; ".join(lines) if lines else "")]
    if what == "move":
        import copy
        cur, to = _slot(gv, b, n), op.get("to_board") or b
        k = _free(gv, to, op.get("to_slot"))
        carried = _pieces_in(gv, b, n)
        (x0, y0), (x1, y1) = _corner(n), _corner(k)
        st = copy.deepcopy(BOARD.state(gv))
        for m in st["pieces"]:
            if any(c["id"] == m["id"] for c in carried):
                m.update(b=to, x=round(m["x"] - x0 + x1, 1), y=round(m["y"] - y0 + y1, 1))
        gv[BOARD.KEY] = st
        home = cur.get("owner") or _power(b)
        cur["owner"] = None if home == _power(to) else home       # on another power's board: whose it is
        gv[NOBLES.KEY][b].pop(str(n))
        gv[NOBLES.KEY].setdefault(to, {})[str(k)] = cur
        return [f"{cur['name']} moves from {_where(b, n)} to {_where(to, k)}"]
    if what == "draw":
        deck, power = op.get("deck"), _power(b or "")
        if deck not in DECKS.NOBLE_DECKS + ("title",):
            raise ValueError("Draw a noble or a title")
        if deck == "title":
            if not power or power in seated:
                raise ValueError("A title is drawn here for a power without a player: a player draws it from the hand panel")
        else:
            n = _free(gv, b, n)
        DECKS.refill(db, game, deck)
        cards = DECKS._deck(db, game, deck)
        if not cards:
            raise ValueError(f"No card left in the {DECKS.DECK_LABELS[deck]} deck")
        if deck == "title":
            _to_npp(gv, cards[0], power)
            db.flush()
            return [f"{_label(power)} draws {cards[0].card.name}"]
        _seat(gv, cards[0], b, n)
        db.flush()
        return [f"{cards[0].card.name} drawn from the {DECKS.DECK_LABELS[deck]} deck into {_where(b, n)}"]
    if what in ("give", "return"):
        inst = _inst(db, game, op.get("card"))
        if inst.card.deck_type != "title":            # the bonus noble among them too
            raise ValueError("Only a title")
        if what == "return":
            if inst.state != NPP:
                raise ValueError("That title is not in an open hand")
            _drop_from_hands(gv, inst.id)
            _to_deck(db, game, inst)
            return [f"{inst.card.name} back into the Titles deck"]
        p = op.get("power")
        if p not in RELATIONS.MINORS + COS.ORDER or p in seated:
            raise ValueError("Only to a power without a player")
        if inst.state != "in_hand" or not player or player not in seated or inst.held_by_player_id != seated[player].id:
            raise ValueError("That card is not in your hand")
        _to_npp(gv, inst, p)
        return [f"{inst.card.name} from {_label(player)} to the hand of {_label(p)}"]
    if what == "setup":
        if any(NOBLES.state(gv).values()):
            raise ValueError("There are nobles on the boards already")
        rep = set_up_1110(db, game, gv)
        return [f"The 1110 nobles take their boards: {rep['nobles']} nobles, {rep['pieces']} pieces"
                + (f"; not placed: {', '.join(rep['missing'])}" if rep["missing"] else "")]
    raise ValueError(f"Unknown operation {what!r}")


# ── the 1110 nobles ──────────────────────────────────────────────────────────

@lru_cache(maxsize=1)
def tts_1110() -> dict:
    """The nobles as the designer's Tabletop Simulator module lays them out for 1110,
    their cards and their counters (scripts/cos/cos_tts_nobles.py)."""
    with open(_SETUP, encoding="utf-8") as f:
        return json.load(f)


# "Economy Points (Econ): Give each noble 3 econ" (Scenarios guide v20261201, 18); the King of
# Norway has 25 (16.2.1), the Italian noble of Tripoli's Genoese Assistance the 8 of its card
ECON = {"tripoli": ("econ-5", "econ-3"), HOLY: ("econ-10", "econ-10", "econ-5")}


def _spots(gv: dict, n: int, pieces, econ) -> List[Tuple[str, float, float]]:
    """Where the pieces of a noble go in its slot: the stack marker by its name, the
    entourage in rows of four, the baggage train on the right."""
    x, y = _corner(n)
    group = {p: g["id"] for g in BOARD.definition()["groups"] for p in g["p"]}
    out, k = [], 0
    for p in pieces:
        if group.get(p) == "stacks":
            out.append((p, x + 278, y + 24))
        else:
            out.append((p, x + 34 + (k % 4) * 45, y + 138 + (k // 4) * 45))
            k += 1
    return out + [(p, x + 252, y + 138 + i * 28) for i, p in enumerate(econ)]


def set_up_1110(db, game, gv: dict) -> dict:
    """The nobles of 1110 on their boards with their cards, counters and econ."""
    data, seated = tts_1110(), DECKS._players(game)
    deal_npp_hands(db, game, gv)
    by = {}
    for i in DECKS._insts(db, game):
        by.setdefault(i.card.card_natural_id, i)
    st = BOARD.state(gv)
    out = {"nobles": 0, "pieces": 0, "missing": []}

    def usable(nid):
        """The card, where the set-up may take it from: its deck, an open hand, its power's own hand."""
        i = by.get(nid)
        if i is None or i.state not in ("in_deck", NPP) and not (
                i.state == "in_hand" and i.card.is_home_card and i.held_by_player_id in [p.id for p in seated.values()]):
            out["missing"].append(i.card.name if i else nid)
            return None
        return i

    for power, nobles in data.items():
        if power == "hands":
            continue
        board = f"nobles-{power}"
        for noble in nobles:
            inst = usable(noble["card"])
            if inst is None:
                continue
            n = _seat(gv, inst, board, None)
            out["nobles"] += 1
            for nid in noble["with"]:
                c = usable(nid)
                if c is not None:
                    _assign(db, game, gv, c, board, n)
            for pid, x, y in _spots(gv, n, noble["pieces"], ECON.get(power, ("econ-3",))):
                cap = BOARD.cap(pid)
                if cap is not None and sum(1 for m in st["pieces"] if m["p"] == pid) >= cap:
                    out["missing"].append(BOARD.piece_name(pid))
                    continue
                st["seq"] = int(st.get("seq") or 0) + 1
                st["pieces"].append({"id": st["seq"], "p": pid, "b": board, "x": round(x, 1), "y": round(y, 1), "f": 0})
                out["pieces"] += 1
    gv[BOARD.KEY] = st
    for power, nids in data["hands"].items():
        for nid in nids:
            c = usable(nid)
            if c is not None:
                _to_hand(db, game, gv, c, power)
    # the events in play with a noble: the Holy Lance, the True Cross, Tripoli's Genoese Assistance
    for name, power, role in (("Holy Lance", "antioch", "Marshall"), ("True Cross", "jerusalem", "Faction Head"),
                              ("Genoese Assistance Available", "tripoli", None)):
        inst = next((i for i in DECKS._insts(db, game, state="in_play") if i.card.name == name), None)
        for k, s in (NOBLES.state(gv).get(f"nobles-{power}") or {}).items():
            if inst is not None and (role is None or any(m["name"].startswith(role) for m in s["mods"])):
                _assign(db, game, gv, inst, f"nobles-{power}", int(k))
                break
    db.flush()
    return out
