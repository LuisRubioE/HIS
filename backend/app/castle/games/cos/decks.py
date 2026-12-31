"""Castles of Sand: the card catalogue and the decks.

The catalogue (cards.csv, beside this file) was built from the print sheets
``CoS Cards Large v20261101.pdf`` and ``CoS Cards Small v20261101.pdf``:

  main      Main Event (119). Value = CP; the back shows it.
  response  Response (65). Value = the CP it costs (negative).
  levant, eastern, southern, western    the Noble decks.
  title     Titles (generic, unique and holy).
  faction   Royal and Office cards. Each major power holds one Head, Heir,
            Regent, Marshall, Chancellor and Treasurer from the start (home
            cards); the 9 spare Heads and Regents are the minor powers'.

A card's rarity line is kept as the description's last line ("Rarity: 1110,
Unique, Mandatory"). "Mandatory" is only recorded: it is not CASTLE's
"mandatory" card type, which carries Here I Stand's own rules.

What the server does (the rest is played by hand, as PIP's first version):

* the 1110 deck set-up (set_up_1110), as Daniel Hartsig described it on
  4 Dec 2026 where it differs from the Scenarios guide;
* the New Year: the decade's unique cards and the draw of 3 for a category a player is out of (new_year);
* a deck that runs out is made again from its own discard pile (refill).
"""
import csv
import os
import re
from datetime import datetime, timezone
from typing import Dict, List, Optional

from ... import models
from ...rng import rng_for
from . import setup as COS
from . import timers as TIMERS_

CSV_PATH = os.path.join(os.path.dirname(__file__), "cards.csv")
EVENT_DECKS = ("main", "response")
NOBLE_DECKS = ("levant", "eastern", "southern", "western")
DECKS = EVENT_DECKS + NOBLE_DECKS + ("title", "faction")
DECK_LABELS = {
    "main": "Main Event", "response": "Response", "levant": "Levant Nobles", "eastern": "Eastern Nobles",
    "southern": "Southern Nobles", "western": "Western Nobles", "title": "Titles", "faction": "Faction",
}

_RARITY = re.compile(r"^Rarity:\s*(.*)$", re.M)


def rarity(card) -> dict:
    """{"decade": 1110 | None, "rarity": "Unique" | "Rare" | ..., "tags": [...]}"""
    m = _RARITY.search(card.description or "")
    parts = [p.strip() for p in (m.group(1) if m else "").split(",") if p.strip()]
    decade = int(parts.pop(0)) if parts and parts[0].isdigit() else None
    return {"decade": decade, "rarity": parts[0] if parts else None, "tags": parts[1:]}


# A card its own text keeps on the table: placed in Ongoing Events (the page's Active Events), or
# assigned to a noble, or with something placed on it (Daniel Hartsig, 31 Dec 2026: "check the
# scripting for all events labeled 'place in Active Events'").
_STAYS = re.compile(r"(?:plac|assign)\w* this card|(?:on|with) this card|ongoing events|while assigned|marriage cards", re.I)


def mandatory(card) -> bool:
    return "Mandatory" in rarity(card)["tags"]


def stays(card) -> bool:
    return card.deck_type in EVENT_DECKS and bool(_STAYS.search(card.description or ""))


def played_to(card) -> str:
    """Where an event goes once played or revealed: on the table when its text keeps it there,
    out of play when it is unique, else to the discard pile."""
    return "in_play" if stays(card) else "removed" if rarity(card)["rarity"] == "Unique" else "discarded"


def brief(inst) -> dict:
    """What year.py keeps of a card played this turn."""
    return {"id": inst.id, "name": inst.card.name, "mandatory": mandatory(inst.card)}


# ── the catalogue ────────────────────────────────────────────────────────────

def load_catalog(db) -> int:
    """Insert the bundled catalogue when CASTLE has no Castles of Sand card yet.
    A catalogue already there (imported or edited by an admin) is left alone."""
    if db.query(models.CastleCard.id).filter(models.CastleCard.game_type_code == "cos").first():
        fix_texts(db)
        return 0
    n = 0
    with open(CSV_PATH, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            db.add(models.CastleCard(
                game_type_code="cos", card_natural_id=row["card_natural_id"], name=row["name"],
                description=row["description"] or None, card_type=row["type"] or None,
                deck_type=row["deck_type"], ops_value=int(row["ops_value"] or 0),
                is_home_card=row["type"] == "home", home_card_faction=row["home_card_faction"] or None,
                available_from_turn=int(row["available_from_turn"] or 1),
            ))
            n += 1
    db.flush()
    return n


def fix_texts(db) -> int:
    """TEXT_FIXES on a catalogue already loaded; a card edited since (the old fragment
    gone) is left alone."""
    n = 0
    for nid, (old, new) in TEXT_FIXES.items():
        for card in db.query(models.CastleCard).filter(models.CastleCard.game_type_code == "cos",
                                                       models.CastleCard.card_natural_id == nid):
            if card.description and old in card.description:
                card.description = card.description.replace(old, new)
                n += 1
    if n:
        db.flush()
    return n


# ── helpers ──────────────────────────────────────────────────────────────────

def _insts(db, game, **where) -> List[models.CastleGameCardInstance]:
    q = db.query(models.CastleGameCardInstance).filter(models.CastleGameCardInstance.game_id == game.id)
    for k, v in where.items():
        q = q.filter(getattr(models.CastleGameCardInstance, k) == v)
    return q.all()


def _players(game) -> Dict[str, models.CastleGamePlayer]:
    return {p.faction: p for p in game.players if p.faction in COS.ORDER and p.status == "confirmed"}


def _order(game) -> List[str]:
    cos = (game.game_variables or {}).get("cos") or {}
    seated = _players(game)
    return [f for f in (cos.get("order") or COS.ORDER) if f in seated]


def _to_hand(inst, player) -> None:
    inst.state = "in_hand"
    inst.held_by_player_id = player.id
    inst.drawn_at = datetime.now(timezone.utc)
    inst.draw_order = None


def _deck(db, game, deck: str) -> List[models.CastleGameCardInstance]:
    """The draw deck, top first."""
    cards = _insts(db, game, deck_type=deck, state="in_deck")
    return sorted(cards, key=lambda i: (i.draw_order is None, i.draw_order or 0, i.id))


def _restack(cards) -> None:
    for pos, inst in enumerate(cards, start=1):
        inst.draw_order = pos


def shuffle(db, game, deck: str, why: str = "") -> None:
    cards = _deck(db, game, deck)
    _restack(rng_for(db, game).shuffled(cards, key=lambda i: i.id, why=why or f"shuffle the {deck} deck"))
    db.flush()


def refill(db, game, deck: str) -> int:
    """An empty draw deck is made again from its discard pile, shuffled."""
    if _deck(db, game, deck):
        return 0
    pile = _insts(db, game, deck_type=deck, state="discarded")
    for inst in pile:
        inst.state = "in_deck"
        inst.held_by_player_id = None
    db.flush()
    shuffle(db, game, deck, why=f"the {deck} discard pile becomes the draw deck")
    return len(pile)


def draw(db, game, player, deck: str) -> Optional[models.CastleGameCardInstance]:
    refill(db, game, deck)
    cards = _deck(db, game, deck)
    if not cards:
        return None
    _to_hand(cards[0], player)
    db.flush()
    return cards[0]


def flip_top(db, game, deck: str = "main") -> Optional[models.CastleGameCardInstance]:
    """The top card of a draw deck, resolved at once (a proxy's turn): it goes
    where a played event goes."""
    refill(db, game, deck)
    cards = _deck(db, game, deck)
    if not cards:
        return None
    inst = cards[0]
    inst.state = played_to(inst.card)
    inst.held_by_player_id = None
    inst.draw_order = None
    db.flush()
    return inst


def held(db, game, player, deck: str) -> int:
    return sum(1 for i in _insts(db, game, held_by_player_id=player.id, state="in_hand") if i.deck_type == deck)


# ── the 1110 scenario (Scenarios guide v20261201, 10. Event Decks) ─────────

# 1095 cards kept in play; every other 1095 card is out of play.
KEEP_1095 = ("Holy Lance", "True Cross", "Treaty of Devol", "Genoese Assistance Available")
# In play in front of these powers (Tripoli is not a player: in play, unheld).
IN_PLAY = {"byzantium": "Treaty of Devol", "antioch": "Holy Lance",
           "jerusalem": "True Cross", "tripoli": "Genoese Assistance Available"}
# "Antioch: "Holy Lance" assigned to their Marshal. Jerusalem: "True Cross" assigned to
# their Faction Head." (v20261201). Noted on the card in play and in the journal.
# Tripoli's Genoese have been there for a while: 3 turns left of the card's 6 (Daniel Hartsig, 31 Dec 2026)
TIMERS = {"Genoese Assistance Available": 3}
ASSIGNED = {"Holy Lance": "Marshall", "True Cross": "Head"}
# Each set's two cards: keep one, the other goes back face down to its deck. A name with
# copies of several decades is offered as the 1110 copy (_find, prefer_decade=1110): Set A's
# Genoese Assistance is COS-078, while Tripoli keeps the 1095 copy in play (COS-069).
# Set G (Damascus, Mosul, Aleppo, Vasilids, Rubenids: "Nizari Seize Power" or "Exodus")
# replaces Set F or B when those are not in play; CASTLE seats the six majors.
OFFERS = {
    "byzantium": ("Venetian Assistance Available", "Genoese Assistance Available"),           # Set A
    "seljuk": ("Turkoman Migration", "Marash Earthquake"),                                    # Set B
    "antioch": ("Pontiff Supports the See of Antioch", "Marriage to the Sicilian Countess Dowager"),  # Set C
    "artoquids": ("Athanasius Quarrels with Bar-Sabuni", "Riots in Baghdad"),                 # Set D
    "jerusalem": ("Holy Sepulcher Keys Returned", "Fear of Reprisal"),                        # Set E
    "fatimids": ("Danishmends Support Coup", "Rubenid Sneak Attack"),                         # Set F
}
# Card texts corrected after the catalogue was loaded (load_catalog leaves a loaded
# catalogue alone): (old fragment, new), applied once where the old one is still there.
TEXT_FIXES = {
    "COS-031": ("If that power sacks a city or metropolis, they may discard this card to force the surrender "
                "and full annexation of any non-capital, non- regional center settlement",
                "If that power sacks a city or metropolis, at any point they may discard this card to force the "
                "surrender and full annexation of any non-capital, non-regional center settlement"),
}
TOP = 30          # the decade's unique cards are shuffled into the top 30 cards


def _find(cards, name, prefer_decade=None):
    hits = [i for i in cards if i.card.name.lower() == name.lower()]
    if prefer_decade is not None:
        hits.sort(key=lambda i: rarity(i.card)["decade"] != prefer_decade)
    return hits[0] if hits else None


def _into_top(db, game, deck: str, uniques, why: str) -> None:
    """Shuffle ``uniques`` into the top TOP cards of ``deck`` (New Year, 2)."""
    rng = rng_for(db, game)
    rest = [i for i in _deck(db, game, deck) if i not in uniques]
    top = rng.shuffled(rest[:TOP] + list(uniques), key=lambda i: i.id, why=why)
    for inst in uniques:
        inst.state, inst.held_by_player_id = "in_deck", None
    _restack(top + rest[TOP:])
    db.flush()


def _deal_uniques(db, game, uniques, why: str) -> Dict[str, str]:
    """Shuffle the unique cards, deal one to each player in turn order; the rest
    go into the top 30 of the Main Event deck (or of their own deck)."""
    rng = rng_for(db, game)
    pool = rng.shuffled(list(uniques), key=lambda i: i.id, why=why)
    seated, dealt = _players(game), {}
    for f in _order(game):
        if not pool:
            break
        inst = pool.pop(0)
        _to_hand(inst, seated[f])
        dealt[f] = inst.card.name
    for deck in EVENT_DECKS:
        left = [i for i in pool if i.deck_type == deck]
        if left:
            _into_top(db, game, deck, left, why=f"{why}: the rest into the top {TOP}")
    db.flush()
    return dealt


def set_up_1110(db, game) -> dict:
    """The event decks of the 1110 scenario; then the first New Year draw.
    Returns what was done, for the journal."""
    rng = rng_for(db, game)
    seated = _players(game)
    cards = [i for i in _insts(db, game, state="in_deck") if i.deck_type in EVENT_DECKS]
    out = {"out_of_play": [], "in_play": {}, "offers": {}, "missing": [], "rare_discarded": {}}

    offered = {n.lower() for pair in OFFERS.values() for n in pair}
    keep = {n.lower() for n in KEEP_1095}
    # 1. the 1095 cards out of play, but the four kept and those a set is offered;
    #    an offered name with a later copy (Exodus) is offered as the later card,
    #    so its 1095 copy goes out of play too
    later = {i.card.name.lower() for i in cards if (rarity(i.card)["decade"] or 0) > 1095}
    spared = keep | (offered - later)
    for inst in cards:
        r = rarity(inst.card)
        if r["decade"] == 1095 and inst.card.name.lower() not in spared:
            inst.state = "removed"
            out["out_of_play"].append(inst.card.name)
    live = [i for i in cards if i.state == "in_deck"]
    # 2. in play in front of their powers (the Holy Lance with Antioch's Marshal, the True
    #    Cross with Jerusalem's Faction Head)
    assigned: Dict[str, str] = {}
    ticking = []
    for who, name in IN_PLAY.items():
        inst = _find(live, name, prefer_decade=1095)
        if inst is None:
            out["missing"].append(name)
            continue
        inst.state = "in_play"
        inst.held_by_player_id = seated[who].id if who in seated else None
        out["in_play"][who] = name + (f", assigned to the {ASSIGNED[name]}" if name in ASSIGNED else "")
        if name in ASSIGNED:
            assigned[str(inst.id)] = ASSIGNED[name]
        if name in TIMERS:
            ticking.append((inst.id, name, TIMERS[name]))
            out["in_play"][who] += f", timer {TIMERS[name]}"
        live.remove(inst)
    # 3. each set's two cards, to choose from (the later decade when a name repeats)
    gv = dict(game.game_variables or {})
    cos = dict(gv.get("cos") or {})
    cos["offers"] = {}
    cos["assigned"] = assigned
    for iid, name, left in ticking:
        TIMERS_.set_timer(gv, iid, name, left)
    for f in _order(game):
        ids = []
        for name in OFFERS.get(f, ()):
            inst = _find(live, name, prefer_decade=1110)
            if inst is None:
                out["missing"].append(name)
                continue
            _to_hand(inst, seated[f])
            live.remove(inst)
            ids.append(inst.id)
        if len(ids) > 1:
            cos["offers"][f] = ids
        out["offers"][f] = [db.get(models.CastleGameCardInstance, i).card.name for i in ids]
    # 4. the rare cards: half of each deck to the discard pile
    for deck in EVENT_DECKS:
        rares = [i for i in live if i.deck_type == deck and rarity(i.card)["rarity"] == "Rare"]
        rares = rng.shuffled(rares, key=lambda i: i.id, why=f"split the rare {deck} cards")
        gone = rares[: len(rares) // 2]
        for inst in gone:
            inst.state = "discarded"
        out["rare_discarded"][deck] = len(gone)
    db.flush()
    for deck in EVENT_DECKS:
        shuffle(db, game, deck, why=f"the 1110 {deck} deck")
    cos["first_new_year"] = True
    # 5. Daniel Hartsig, 18 Dec 2026: "The initial card selected by each power is secret
    #    from the others. The unselected card [is] returned to the appropriate pile before
    #    the event deck is built and cards dealt", so the deal waits for every choice.
    cos["deal_pending"] = bool(cos["offers"])
    cos["returned_offers"] = []
    gv["cos"] = cos
    game.game_variables = gv
    db.flush()
    if cos["deal_pending"]:
        out["deal_pending"] = True
        return out
    out.update(_build_and_deal(db, game))
    return out


def _build_and_deal(db, game) -> dict:
    """The top 30 and the first hands (1110 set-up, step 5), once every set's
    choice is made. Daniel Hartsig, 4 Dec 2026: "the top 30 cards of the draw deck
    are removed, the remaining 1095 cards and all of the 1110 cards are shuffled in,
    and all are placed back on top of the deck before each player draws the rest of
    their starting hand. The response draw deck follows a similar process."
    No unique card is dealt to each player at the start (the guide's 8.5). The
    dated cards are the unique ones, and the cards a set returned go with them."""
    gv = dict(game.game_variables or {})
    cos = dict(gv.get("cos") or {})
    returned = set(cos.get("returned_offers") or [])
    live = [i for i in _insts(db, game, state="in_deck") if i.deck_type in EVENT_DECKS]
    uniques = [i for i in live if rarity(i.card)["rarity"] == "Unique" or i.id in returned]
    out = {"top30": {}}
    for deck in EVENT_DECKS:
        mine = [i for i in uniques if i.deck_type == deck]
        if mine:
            _into_top(db, game, deck, mine, why=f"the 1095 and 1110 {deck} cards into the top {TOP}")
            out["top30"][deck] = len(mine)
    cos.update(deal_pending=False, returned_offers=[])
    gv["cos"] = cos
    game.game_variables = gv
    db.flush()
    out["drawn"] = draw_up(db, game)
    return out


def keep_offer(db, game, faction: str, keep_id: int) -> dict:
    """The set's choice, secret from the other players: keep ``keep_id``; the other
    card goes back face down to its deck. While the 1110 deal waits for the
    choices (Daniel Hartsig, 18 Dec 2026), the last choice builds the top 30 with
    the returned cards in it and deals the hands (_build_and_deal). In a game set up
    before that, the card goes straight into the top 30 and the hand is made up
    again. Returns {"returned": names, "dealt": the deal's report or None}."""
    gv = dict(game.game_variables or {})
    cos = dict(gv.get("cos") or {})
    offers = dict(cos.get("offers") or {})
    ids = offers.get(faction)
    if not ids or keep_id not in ids:
        raise ValueError("No such choice to make")
    back = []
    for i in ids:
        if i == keep_id:
            continue
        inst = db.get(models.CastleGameCardInstance, i)
        if inst and inst.state == "in_hand":
            inst.state, inst.held_by_player_id, inst.draw_order = "in_deck", None, None
            back.append(inst)
    db.flush()
    offers.pop(faction)
    cos["offers"] = offers
    pending = bool(cos.get("deal_pending"))
    if pending:
        cos["returned_offers"] = list(cos.get("returned_offers") or []) + [i.id for i in back]
    gv["cos"] = cos
    game.game_variables = gv
    db.flush()
    names = ", ".join(i.card.name for i in back)
    if pending:
        return {"returned": names, "dealt": _build_and_deal(db, game) if not offers else None}
    for deck in {i.deck_type for i in back}:
        _into_top(db, game, deck, [i for i in back if i.deck_type == deck],
                  why=f"{faction} returns a card face down into the top {TOP}")
    p = _players(game).get(faction)
    if p is not None:
        for deck in {i.deck_type for i in back}:
            while held(db, game, p, deck) < COS.HAND.get(deck, 0) and draw(db, game, p, deck) is not None:
                pass
    return {"returned": names, "dealt": None}


# ── the New Year (Guidebook, TURNS 2) ────────────────────────────────────────

def draw_up(db, game, only_empty: bool = False) -> Dict[str, Dict[str, int]]:
    """In turn order, each player draws Main Event and Response cards until
    holding 3 of each. In the New Year (only_empty) a player draws 3 of a
    category only if out of cards of it (Daniel Hartsig, 4 Dec 2026: "This
    forces everyone to play through their events")."""
    seated, drawn = _players(game), {}
    for f in _order(game):
        p = seated[f]
        for deck, n in COS.HAND.items():
            if only_empty and held(db, game, p, deck) > 0:
                continue
            got = 0
            while held(db, game, p, deck) < n and draw(db, game, p, deck) is not None:
                got += 1
            if got:
                drawn.setdefault(f, {})[deck] = got
    return drawn


def new_year(db, game, turn: int, since: Optional[int] = None) -> dict:
    """The New Year of CASTLE turn ``turn``: the draw, then the decade's unique
    cards when the year opens a decade (they entered the decks at this turn).
    After a long Pass Time (``since`` is the turn before it, 5 years back) a
    decade the years passed through counts too."""
    out = {"drawn": draw_up(db, game, only_empty=True)}
    year = COS.year_of(turn)
    since = turn - 1 if since is None else since
    decades = [t for t in range(since + 1, turn + 1) if t > 1 and COS.year_of(t) % 10 == 0]
    if decades:
        fresh = [i for i in _insts(db, game, state="in_deck") if i.turn_entered in decades
                 and i.deck_type in EVENT_DECKS and rarity(i.card)["rarity"] == "Unique"]
        if fresh:
            out["uniques_dealt"] = _deal_uniques(
                db, game, fresh, why=f"the {', '.join(str(COS.year_of(t)) for t in decades)} unique cards")
    if turn - since > 1:
        out["years_passed"] = turn - since
    gv = dict(game.game_variables or {})
    cos = dict(gv.get("cos") or {})
    cos.update(first_new_year=False)
    gv["cos"] = cos
    from . import year as YEAR
    YEAR.start_year(gv)
    game.game_variables = gv
    db.flush()
    return out
