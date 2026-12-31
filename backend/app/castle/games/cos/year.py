"""Castles of Sand: the year, as the Guidebook runs it (TURNS).

New Year: the draw (decks.new_year), then
  bid    each player secretly bids CP for the turn order; the bids are revealed
         together when all are in, and paid;
  order  from the highest bidder to the lowest (ties: the earlier in the turn
         order first), each stays where they are or swaps places with a player
         who has not chosen yet. A swap may settle a tie the other way, so who
         chooses next is worked out again after each choice; the last one has
         no one left to swap with and stays;
  main   each player puts one Main Event face down and adds its CP to the pool.
Then six turns, each a player phase and an interim:
  player the dominant player reveals their face-down Main Event, and whoever
         can pay for it is asked whether to neutralize it first; then the
         active player calls a council (2 CP per council token expended, this
         one too), whose token goes on a minor power, and keeps the Acting
         Player token until they press "Next"; it goes round in turn
         order; when the dominant player passes they gain 5 CP and the
         interim begins;
  interim the season's event, by hand; ending it hands the dominant player
         token to the next in the turn order. After the sixth interim the year
         is over: CASTLE's next turn is the next year.

Proxies (powers with no player; Guidebook 2.2 and the Player Phase): the
server passes for a proxy that is the Acting Player; a proxy that is dominant
passes on its first turn of the token and goes to the interim on its second;
on its turn the ruling player resolves the top card of the Main Event deck
instead of a face-down card.
The Ruling Player token (Guidebook 3.3) goes to the first player in the turn
order once the order is set; after each single choice it is passed to the next
player in turn order.

Optional rules (cos.options, set before any bid of the year is in):
  initiative "option1"  from the lowest bidder up, each stays or takes any
                        position, the others shifting to make room;
             "option2"  from the lowest bidder up, each stays or swaps with
                        any other power;
  ruling_bid            a second secret bid: the highest wins the Ruling Player
                        token (both bids are paid);
  pass_time             when every player bids 0, time passes: one exploding pip die per
                        player; a total up to the number of players is a short
                        pass (1 year), more a long pass (5 years).
Ties go to the power higher in the turn order (Guidebook 3): it counts as the
higher bidder, so it picks first in the standard rule and later in options 1
and 2, which go from the lowest bidder up.

Public state: game_variables.cos (stage, order, dominant, active, cp, council,
bids_in, bids, picks, main_set, revealed, ruling, options, pass_time). Secret state, never sent with the
game (schemas._scrub_game_variables): game_variables.cos_secret =
{"bids": {power: n}, "ruling_bids": {power: n},
"main": {power: {"id": card instance, "cp": n}}}.
Nothing here enforces the event texts: the board and the cards are moved by hand.
"""
import copy
from typing import Callable, Dict, List, Optional, Tuple

from . import setup as COS
from . import relations as REL

SECRET = "cos_secret"
STAGES = ("bid", "order", "main", "player", "interim", "year_end", "pass_time")
INITIATIVE = {"standard": "Highest bidder first: stay, or swap with a player who has not chosen",
              "option1": "Lowest bidder first: stay, or take any position (the others shift)",
              "option2": "Lowest bidder first: stay, or swap with any other power"}
OPTION_TEXT = {
    "ruling_bid": "Bidding for Ruling Player: a second secret bid, the highest wins the Ruling Player token",
    "pass_time": "Pass Time / Period of Peace: if all players bid 0, time passes (1 or 5 years)",
}
SHORT_PASS = [
    "All locations under siege surrender and are occupied; the defending units go on the turn track",
    "Crusade and jihad nobles go to their current target, devastating the path; roll a die: even, "
    "disband the units and econ there and fully convert it; odd, remove half and place it under siege. "
    "Then remove half of each crusade's or jihad's units and econ",
    "Turn track up 1 year (units on that year return to their pools); deactivate all minor powers; "
    "mercenaries and militia return to their pools",
    "Remove half of the depletion in each theater; each major power removes 2 devastation or unrest in "
    "its theater, then the ruling player removes 2 in each theater",
    "Major powers earn trade and harvest income and may repay loans; empires roll on their focus tables",
    "Advance all timers 6 times (CASTLE does the truces); refresh all council tokens, free (CASTLE does it "
    "when the period of peace ends)",
    "In turn order, each player may play a mandatory Main Event and add its CP, or discard a "
    "non-mandatory one; each may discard 1 reaction",
]
LONG_PASS = [
    "All locations under siege surrender: fully convert them to the besieging power",
    "For each crusade or jihad target roll a die: even, fully convert it to the crusade or jihad; all "
    "crusade and jihad units, nobles and econ go back to their pools",
    "Turn track up 5 years; deactivate all minor powers; units on the turn track, crusade and jihad units "
    "and nobles, militia, mercenaries and garrisons go back to their pools",
    "Each major power moves its nobles to the capital or a regional center in their titled area, with "
    "their guards; each noble's econ becomes 3; half of the professional units go back to the pools, "
    "the rest are spread among nobles or owned regional centers",
    "Remove all depletion; each power removes 4 devastation or unrest in its theater, and the ruling "
    "player 4 in each theater",
    "Major powers earn trade and harvest income twice and repay all loans; empires roll twice on their "
    "focus tables",
    "Remove all alliances and timers (loans, truces, build and demolition tokens); refresh all council "
    "tokens, free (CASTLE removes the alliances and truces and refreshes the tokens when the period of peace ends)",
    "+1 to all complete trade routes",
    "Each major power fully converts one owned location to its culture and two adjacent locations to its "
    "political control",
    "Each minor power fully converts one adjacent location to its political control (the ruling player "
    "chooses until each has moved)",
    "Each patriarch fully converts one location within 2 areas (the ruling player chooses for "
    "uncontrolled patriarchs)",
    "The ruling player adjusts 12 relationships up or down 1",
    "In turn order, each player plays a mandatory Main Event without gaining CP until none is left, then "
    "discards the Main and reaction events and draws a new hand of 3 of each; each player gains 10 CP",
    "The ruling player disbands one noble from each player",
]
PASS_GAIN = 5            # the dominant player's pass (Player Phase, Action Phase 1.2)
NULLIFY_COST = 20        # any player, a non-mandatory Main Event or Response card (Daniel Hartsig, 31 Dec 2026)
UPKEEP_GAIN = 5          # each player, every interim (Bureaucratic Upkeep)
REFRESH_COST = 15        # a council token in the player phase (Command Points 3)
UPKEEP_REFRESH = 5       # ... and during the interim (Bureaucratic Upkeep)

# The interim, step by step (Guidebook, Interim Phase), for the players to tick off.
INTERIM_COMMON = [
    "Holy War Progress: the ruling player picks a Military Order location to raid a power it has negative "
    "relations with; then the dominant player moves and attacks with all Holy War stacks by the script",
    "Progress Timers: reduce all event and Holy War timers by one; complete events, discard expired cards, "
    "bring Holy War stacks on when their timers run out (truce timers: CASTLE ticks them when the interim ends)",
    "Construction: remove 1 build and 1 demolition token from each location not under siege (a breach per "
    "demolition token removed; CASTLE does it with the button in the Map control panel); Military Order "
    "locations upgrade their fortifications",
    "Banking: remove uncontrolled econ not under siege; major powers move econ between treasury and stacks "
    "within LOC4 of the capital or a regional center; NPP stacks at home gain econ up to 1 per unit",
    "Move All Convoys (1d10 on land, 3d10 on water; the ruling player may call one movement event each)",
    "Replenish Stockpiles: desertion, foraging, stabilize, off-board supply, on-board supply",
    "Bureaucratic Upkeep: each player gains 5 CP (done by CASTLE) and may refresh council tokens for 5 CP each",
    "Resolve Relations: every check on the Relationship Board is rolled once, 2d6 + the relation + its modifiers "
    "(rolled by CASTLE with the button on that board)",
]
INTERIM_SEASON = {
    1: ["Recruit (check the Agreement Board for bonuses): disband captured NPP nobles; titles and nobles; "
        "engineers; units (mercenaries, capital and title units, professional units, militia)"],
    2: ["Popularity: the ruling player picks 3 titled nobles (+2 relations: remove 1 devastation; positive: "
        "remove 1 unrest)",
        "Strife: the ruling player picks 3 titles (-2 relations: add 1 devastation; negative: add 1 unrest)",
        "NPPs: each player removes 1 unrest from an NPP location, then adds 1 to an NPP location",
        "Prepare for Trade: tally next turn's trade income"],
    3: ["Contract and Expand Routes on the Agreement Board, right to left",
        "Local Trade: the capital earns its DV + 1, and it and each owned unbesieged regional center 2; −1 per "
        "Italian Quarter, devastation and unrest in owned locations; +1 per Public Works (a +1 tile on its DV); it may "
        "be below 0; the Feudal and Nomad economies halve all but the capital's DV (counted and collected in the Map "
        "control panel)",
        "Foreign Trade: 1× each import, 2× each export, 3× each pilgrimage site per matching pilgrim import, "
        "plus route bonuses",
        "Strengthen Routes: complete routes gain a +1 marker (max two)"],
    4: ["Replace capital: minor powers without their capital take their highest DV location",
        "Despawn NPPs not in a Holy War stack, a siege, an event or an allied stack",
        "Return to the Fields: major powers may disband units freely; militia kept add Poor Harvest tokens",
        "Pay Wages/Maintenance: 1 econ per army unit and siege weapon, 5 per naval unit; 5 per depot and "
        "embassy; the Feudal economies pay only mercenary and naval units, depots and embassies; half of the unpaid "
        "are disbanded"],
    5: ["Weather: the ruling player places 3 + 3 Good Harvest tokens, then 3 + 3 Poor Harvest tokens",
        "Harvest: tokens cancel 1:1; 2+ Poor: 2 devastation and 2 unrest; no Poor: remove all depletion; "
        "Good: each owned unbesieged location gives 1 econ (never to the Feudal and Nomad economies); 2+ Good: remove 2 devastation and 2 unrest"],
    6: ["Discard this year's events (those with a timer stay; resolved unique events leave play)",
        "Populate: return this year's turn-track units; each player converts a location's religion; "
        "mercenaries to each theater",
        "Off-board Support: (2d6−8)×10 for Byzantium and the Fatimids, (1d6−3)×10 for the others "
        "(rolled by CASTLE with the button below); a power may instead recruit, or disband, a unit next to its "
        "peripheral areas for every 5 econ gained, or owed",
        "Relations: major powers may remove alliances (a check to degrade with each); the checks to degrade with the "
        "caliphs and the major vassals are placed by CASTLE when the interim ends, for the next interim",
        "Fervor at War!: initiate that religion's Holy War"],
}
INTERIM_ADVANCE = "Advance Player Turn: the next dominant player (done by CASTLE)"
YEAR_END_ADVANCE = ("Check for Victory, then Advance Player Turn: the power with the most VP over 20 wins "
                    "(done by CASTLE when the interim ends)")
OFFBOARD = {"byzantium": (2, 8), "fatimids": (2, 8)}     # (this many d6 - this) x 10; (1, 3) for the others


def interim_steps(t: int) -> List[str]:
    return INTERIM_COMMON + INTERIM_SEASON.get(t, []) + [YEAR_END_ADVANCE if t == 6 else INTERIM_ADVANCE]
COUNCIL_STEP = 2         # CP per expended council token, the one of this council too (Player Phase, Act;
                         # Daniel Hartsig, 31 Dec 2026: the first one costs 2, not 0)


def _label(f: Optional[str]) -> str:
    return COS.LABELS.get(f, f or "no one")


def _cos(gv: dict) -> dict:
    return gv.setdefault("cos", {})


def _secret(gv: dict) -> dict:
    s = gv.setdefault(SECRET, {})
    s.setdefault("bids", {})
    s.setdefault("main", {})
    s.setdefault("ruling_bids", {})
    return s


def options(gv: dict) -> dict:
    o = dict((gv.get("cos") or {}).get("options") or {})
    o.setdefault("initiative", "standard")
    o.setdefault("ruling_bid", False)
    o.setdefault("pass_time", False)
    return o


def set_option(gv: dict, key: str, value) -> List[str]:
    """Choose an optional rule: only while the year's bidding is open and no
    bid is in, so it never changes under a player's feet."""
    cos = _cos(gv)
    if cos.get("stage") != "bid" or cos.get("bids_in"):
        raise ValueError("The optional rules are chosen at the New Year, before any bid is in")
    o = options(gv)
    if key == "initiative":
        if value not in INITIATIVE:
            raise ValueError("The initiative rules are " + ", ".join(INITIATIVE))
        line = f"Initiative: {INITIATIVE[value]}"
    elif key in OPTION_TEXT:
        if not isinstance(value, bool):
            raise ValueError("On or off")
        line = f"{OPTION_TEXT[key].split(':')[0]}: {'on' if value else 'off'}"
    else:
        raise ValueError(f"No optional rule {key!r}")
    o[key] = value
    cos["options"] = o
    return [line]


def start_year(gv: dict) -> List[str]:
    """Open the bidding of a new year. A power with no player bids 0, stays
    where it is in the turn order and puts no Main Event down."""
    cos = _cos(gv)
    cos.setdefault("order", list(COS.ORDER))
    cos.update(stage="bid", turn_in_year=1, bids_in=[], bids=None, picks=None, main_set=[],
               active=None, revealed=False, passed=[], dominant=cos["order"][0], dom_passed=False,
               ruling_bids=None, ruling_won=None, pass_time=None)
    sec = gv.get(SECRET) or {}
    sec.update(bids={}, main={})                 # a battle's secret tactics, if any, stay
    sec.pop("ruling_bids", None)
    gv[SECRET] = sec
    return ["The bidding for the turn order is open"]


def _need(cos: dict, stage: str) -> None:
    if cos.get("stage") != stage:
        raise ValueError(f"Not now: the year is at {cos.get('stage') or 'its start'}, not {stage}")


def bid(gv: dict, faction: str, n: int, seated: List[str], ruling: Optional[int] = None,
        dice: Optional[Callable[[int, int], List[int]]] = None) -> Tuple[List[str], Optional[dict]]:
    """A secret bid (and, with the optional rule, a bid for the Ruling Player);
    it may be changed until the last one is in. When all are in, they are
    revealed and paid, and the order picks begin, or time passes."""
    cos = _cos(gv)
    _need(cos, "bid")
    opt = options(gv)
    cp = int((cos.get("cp") or {}).get(faction, 0))
    r = 0 if ruling is None else ruling
    if not isinstance(n, int) or n < 0 or not isinstance(r, int) or r < 0:
        raise ValueError("A bid is a whole number of CP, 0 or more")
    if r and not opt["ruling_bid"]:
        raise ValueError("Bidding for the Ruling Player is not in use")
    if n + r > cp:
        raise ValueError(f"You have {cp} CP")
    if (cos.get("offers") or {}).get(faction):
        raise ValueError("First make your opening choice: keep one of your set's two cards "
                         "(the other goes back to its deck)")
    sec = _secret(gv)
    sec["bids"][faction] = n
    sec["ruling_bids"][faction] = r
    if faction not in cos["bids_in"]:
        cos["bids_in"] = cos["bids_in"] + [faction]
    order = cos.get("order") or list(COS.ORDER)
    if not all(f in sec["bids"] for f in order if f in seated):
        return [f"{_label(faction)} has bid"], None
    bids = {f: int(sec["bids"].get(f, 0)) for f in order}
    rbids = {f: int(sec["ruling_bids"].get(f, 0)) for f in order} if opt["ruling_bid"] else None
    for f in order:
        cos["cp"][f] = int(cos["cp"].get(f, 0)) - bids[f] - (rbids[f] if rbids else 0)
    # A tie favours the power higher in turn order (Guidebook 1.3, Decisions):
    # it picks first, whichever way the bids run.
    queue = _pick_order(order, bids, opt["initiative"])
    sec["bids"], sec["ruling_bids"] = {}, {}
    lines = [f"{_label(faction)} has bid", "The bids are revealed: " +
             ", ".join(f"{_label(f)} {bids[f]}" for f in sorted(order, key=lambda f: (-bids[f], order.index(f))))]
    won = None
    if rbids:
        best = max(rbids.values())
        won = next((f for f in order if rbids[f] == best and f in seated), None) if best > 0 else None
        lines.append("The bids for the Ruling Player: " + ", ".join(f"{_label(f)} {rbids[f]}" for f in order if f in seated)
                     + (f"; {_label(won)} wins the token" if won else "; no one bid: it goes to the first player"))
    cos.update(bids=bids, ruling_bids=rbids, ruling_won=won)
    if (opt["pass_time"] and dice is not None
            and all(bids[f] == 0 for f in order if f in seated)):
        lines += _pass_time(cos, [f for f in order if f in seated], dice)
        return lines, bids
    cos.update(stage="order", picks={"queue": queue, "done": []})
    lines += _skip_unseated_picks(cos, seated)
    if cos["stage"] == "main":
        lines += _order_set(cos, seated)
    return lines, bids


def _pass_time(cos: dict, players: List[str], dice) -> List[str]:
    """Pass Time / Period of Peace: one exploding pip die per player."""
    from . import battle as BT
    r = BT.roll("pip", max(1, len(players)), dice)
    short = r["total"] <= len(players)
    cos.update(stage="pass_time", active=None, pass_time={
        "faces": r["faces"], "total": r["total"], "players": len(players), "kind": "short" if short else "long",
        "years": 1 if short else 5, "steps": SHORT_PASS if short else LONG_PASS})
    return [f"Every player bid 0: time passes. Pip dice {BT.describe(r)} against {len(players)} players: "
            + ("a short pass, 1 year of inward focus" if short else "a long pass, 5 years of inward focus")]


def end_pass_time(gv: dict) -> List[str]:
    cos = _cos(gv)
    _need(cos, "pass_time")
    years = (cos.get("pass_time") or {}).get("years", 1)
    cos.update(stage="year_end", active=None)
    # Pass Time, short and long: "if time is passed then all tokens are
    # refreshed for free" (Daniel Hartsig, 4 Dec 2026; the Guidebook says
    # "Refresh all campaign tokens"): every council token of every power.
    council = cos.setdefault("council", {})
    for f in cos.get("order") or COS.ORDER:
        council[f] = {c: "ready" for c in COS.COUNCIL}
    cos.pop("council_on", None)
    return [f"The period of peace is over ({years} year{'s' if years > 1 else ''}): "
            "every council token of every power is refreshed; when CASTLE's turn ends, the year marker moves up "
            f"{years} year{'s' if years > 1 else ''} to the New Year"]


def years_passed(gv: dict) -> int:
    """How far the year marker moves when CASTLE's turn ends: 5 years after a
    long Pass Time (Guidebook, Pass Time: "Move the turn tracker up 5 years"),
    otherwise 1 (a short pass is that year's pause)."""
    cos = gv.get("cos") or {}
    pt = cos.get("pass_time") or {}
    if cos.get("stage") == "year_end" and pt.get("years"):
        return max(1, int(pt["years"]))
    return 1


def _pick_order(powers: List[str], bids: dict, rule: str, order: Optional[List[str]] = None) -> List[str]:
    """Who chooses before whom: by the bid, a tie to the earlier in the turn order as it stands."""
    order = order or powers
    sign = -1 if rule == "standard" else 1         # the optional rules go from the lowest bidder up
    return sorted(powers, key=lambda f: (sign * int((bids or {}).get(f) or 0), order.index(f)))


def picker(cos: dict) -> Optional[str]:
    p = cos.get("picks") or {}
    return next((f for f in p.get("queue", []) if f not in p.get("done", [])), None)


def _order_set(cos: dict, seated: List[str]) -> List[str]:
    """The order is set: the first player or proxy holds the Dominant and Active
    Player tokens; the Ruling Player token goes to the first player in the turn
    order, or to the winner of its bid."""
    first = next((f for f in cos["order"] if f in seated), None)
    cos["ruling"] = cos.get("ruling_won") or first
    cos["dominant"] = cos["order"][0]            # and Acting with it, once the Main Events are down (_begin_turn)
    return ["The turn order: " + ", ".join(_label(f) for f in cos["order"])
            + (f". {_label(cos['ruling'])} holds the Ruling Player token" if cos["ruling"] else "")]


def _skip_unseated_picks(cos: dict, seated: List[str]) -> List[str]:
    """Powers with no player stay where they are, and so does the last to choose in the
    standard rule: everyone else has chosen (Daniel Hartsig, 31 Dec 2026)."""
    lines = []
    rule = (cos.get("options") or {}).get("initiative") or "standard"
    while cos.get("stage") == "order":
        f = picker(cos)
        left = [x for x in cos["order"] if x not in cos["picks"]["done"]]
        last = rule == "standard" and len(left) == 1 and len(cos["order"]) > 1
        if f is None or f in seated and not last:
            break
        cos["picks"]["done"].append(f)
        if f in seated:
            lines.append(f"{_label(f)}, the last to choose, stays #{cos['order'].index(f) + 1}")
        _after_pick(cos)
    return lines


def _after_pick(cos: dict) -> None:
    """The next to choose, by the bids and the turn order as it stands now: a swap may have
    put a player above another with the same bid (Daniel Hartsig, 31 Dec 2026)."""
    done = cos["picks"]["done"]
    rule = (cos.get("options") or {}).get("initiative") or "standard"
    left = [f for f in cos["order"] if f not in done]
    cos["picks"]["queue"] = list(done) + _pick_order(left, cos.get("bids") or {}, rule, cos["order"])
    if picker(cos) is None:
        cos.update(stage="main", dominant=cos["order"][0])


def pick(gv: dict, faction: str, swap_with: Optional[str], seated: List[str], to: Optional[int] = None) -> List[str]:
    cos = _cos(gv)
    _need(cos, "order")
    if picker(cos) != faction:
        raise ValueError(f"It is {_label(picker(cos))}'s choice now")
    rule = options(gv)["initiative"]
    order = cos["order"]
    if to is not None:
        if rule != "option1":
            raise ValueError("Taking any position is the optional Initiative rule, option 1")
        if not isinstance(to, int) or not 1 <= to <= len(order):
            raise ValueError(f"A position from 1 to {len(order)}")
        order.remove(faction)
        order.insert(to - 1, faction)
        line = f"{_label(faction)} takes position #{to}; the others shift"
    elif swap_with:
        if rule == "option1":
            raise ValueError("With Initiative option 1, take a position instead of swapping")
        if swap_with not in order or swap_with == faction:
            raise ValueError("Swap with another power in the turn order")
        if rule == "standard" and swap_with in cos["picks"]["done"]:
            raise ValueError(f"{_label(swap_with)} has already chosen")
        i, j = order.index(faction), order.index(swap_with)
        order[i], order[j] = order[j], order[i]
        line = f"{_label(faction)} swaps places with {_label(swap_with)}: now #{j + 1}"
    else:
        line = f"{_label(faction)} stays #{order.index(faction) + 1}"
    cos["picks"]["done"].append(faction)
    _after_pick(cos)
    lines = [line] + _skip_unseated_picks(cos, seated)
    if cos["stage"] == "main":
        lines += _order_set(cos, seated)
    return lines


def pass_ruling(gv: dict, faction: str, seated: List[str]) -> List[str]:
    """The ruling player has made a single choice: the token goes to the next
    player in turn order."""
    cos = _cos(gv)
    holder = cos.get("ruling")
    if holder and holder in seated and holder != faction:
        raise ValueError(f"{_label(holder)} holds the Ruling Player token")
    order = cos.get("order") or list(COS.ORDER)
    start = holder if holder in order else faction
    i = order.index(start)
    nxt = next((f for f in order[i + 1:] + order[:i + 1] if f in seated), None)
    cos["ruling"] = nxt
    return [f"The Ruling Player token passes to {_label(nxt)}"]


TOKENS = {"ruling": "Ruling Player", "dominant": "Dominant Player", "active": "Acting Player"}


def set_token(gv: dict, which: str, power: str, seated: List[str]) -> List[str]:
    """The moderator puts one of the three tokens on a power by hand, to correct the table."""
    cos = _cos(gv)
    if which not in TOKENS:
        raise ValueError("The Ruling, the Dominant or the Acting Player token")
    if power not in (cos.get("order") or COS.ORDER):
        raise ValueError("Which power?")
    if cos.get("stage") in ("bid", "order", "pass_time", "year_end"):
        raise ValueError("The tokens are set when the bids for the turn order are resolved")
    if which == "ruling" and power not in seated:
        raise ValueError(f"{_label(power)} has no player: only a player is the Ruling Player")
    if which == "active" and cos["stage"] != "player":
        raise ValueError("There is an Acting Player only in the player phase")
    if which == "active":
        _hand_over(cos, power)
    cos[which] = power
    return [f"The {TOKENS[which]} token is put on {_label(power)}"]


def choose_main(gv: dict, faction: str, inst_id: int, value: int, seated: List[str]) -> List[str]:
    """Put a Main Event face down and add its CP to the pool. It may be changed
    until everyone has chosen (the CP follow the card)."""
    cos = _cos(gv)
    _need(cos, "main")
    sec = _secret(gv)
    old = sec["main"].get(faction)
    if old:
        cos["cp"][faction] = int(cos["cp"].get(faction, 0)) - int(old.get("cp") or 0)
    sec["main"][faction] = {"id": int(inst_id), "cp": int(value)}
    cos["cp"][faction] = int(cos["cp"].get(faction, 0)) + int(value)
    if faction not in cos["main_set"]:
        cos["main_set"] = cos["main_set"] + [faction]
    lines = [f"{_label(faction)} puts a Main Event face down ({value:+d} CP)" if not old else
             f"{_label(faction)} changes the face-down Main Event ({value:+d} CP)"]
    if all(f in cos["main_set"] for f in seated):
        _begin_turn(cos, 1)
        lines.append(_turn_line(cos, seated))
    return lines


def _turn_line(cos: dict, seated: Optional[List[str]]) -> str:
    d = cos["dominant"]
    if seated is not None and d not in seated:
        return (f"Turn {cos['turn_in_year']}: {_label(d)} is dominant, a proxy: the ruling player "
                "resolves the top card of the Main Event deck")
    return f"Turn {cos['turn_in_year']}: {_label(d)} is the dominant player"


def _begin_turn(cos: dict, t: int) -> None:
    order = cos["order"]
    dom = order[(t - 1) % len(order)]
    cos.update(stage="player", turn_in_year=t, dominant=dom, active=dom, revealed=False, passed=[], dom_passed=False,
               interim_done=[], neutralized=None, acted=False, event=None, responses=[])
    if t == 1:
        cos["offboard_done"] = False
        cos["trade_done"] = []
        cos["harvest_done"] = False


def reveal(gv: dict, faction: str) -> Optional[int]:
    """The dominant player's face-down Main Event: returns its card instance,
    or None when the power has none (no player, or none was put down)."""
    cos = _cos(gv)
    _need(cos, "player")
    if faction != cos.get("dominant"):
        raise ValueError(f"{_label(cos.get('dominant'))} is the dominant player")
    if cos.get("revealed"):
        raise ValueError("The Main Event of this turn is already revealed")
    cos["revealed"] = True
    m = _secret(gv)["main"].pop(faction, None)
    return int(m["id"]) if m else None


def reveal_proxy(gv: dict, seated: List[str]) -> str:
    """A proxy's turn: the ruling player resolves the top card of the Main
    Event deck (the caller flips it). Returns the proxy."""
    cos = _cos(gv)
    _need(cos, "player")
    d = cos.get("dominant")
    if d in seated:
        raise ValueError(f"{_label(d)} has a player: they reveal their own Main Event")
    if cos.get("revealed"):
        raise ValueError("The Main Event of this turn is already revealed")
    cos["revealed"] = True
    return d


def proxies(gv: dict, seated: List[str]) -> List[str]:
    """Proxies pass (Player Phase, Action Phase): one that is merely active
    passes the token on; the dominant proxy does so on its first pass and on
    its second the interim begins."""
    cos = _cos(gv)
    lines = []
    for _ in range(4 * len(cos.get("order") or COS.ORDER)):
        if cos.get("stage") != "player" or not cos.get("revealed") or waiting(cos):
            break
        a = cos.get("active")
        if a in seated:
            break
        if a == cos["dominant"]:
            if cos.get("dom_passed"):
                lines += [f"{_label(a)}, a proxy and the dominant power, passes again"] + _begin_interim(cos, seated)
                break
            cos["dom_passed"] = True
        else:
            cos["passed"] = cos.get("passed", []) + [a]
        _hand_over(cos, _next(cos, a))
        lines.append(f"{_label(a)} (a proxy) passes; {_label(cos['active'])} is the Acting Player")
    return lines


def _entry(card: dict, by: Optional[str], ask: List[str]) -> dict:
    return {"id": card.get("id"), "name": card.get("name"), "by": by, "mandatory": bool(card.get("mandatory")),
            "ask": ask, "neutralized": None}


def _may_pay(cos: dict, card: dict, by: Optional[str], seated: List[str]) -> List[str]:
    """Whom to ask whether they neutralize the card: every other player who has the CP. No
    one, when it is mandatory. What each has is public, so the question gives nothing away."""
    if card.get("mandatory"):
        return []
    return [f for f in cos.get("order") or COS.ORDER
            if f in seated and f != by and int((cos.get("cp") or {}).get(f) or 0) >= NULLIFY_COST]


def main_revealed(gv: dict, card: dict, seated: List[str]) -> List[str]:
    """The Main Event of the turn is face up: "When revealing a main event, ask if it should be
    Neutralized first" (Daniel Hartsig, 31 Dec 2026). card: {"id", "name", "mandatory"}."""
    cos = _cos(gv)
    ask = _may_pay(cos, card, cos.get("dominant"), seated)
    cos["event"] = _entry(card, cos.get("dominant"), ask)
    return [f"Asked first whether they neutralize it ({NULLIFY_COST} CP): {', '.join(_label(f) for f in ask)}"] if ask else []


def response_played(gv: dict, card: dict, by: str, seated: List[str]) -> None:
    """A Response card is played: the others may neutralize it too. Nothing waits for them."""
    cos = _cos(gv)
    if cos.get("stage") in ("player", "interim"):
        cos["responses"] = [r for r in cos.get("responses") or [] if r.get("id") != card.get("id")][-9:] \
            + [_entry(card, by, _may_pay(cos, card, by, seated))]


def waiting(cos: dict) -> List[str]:
    """Whose answer about the revealed Main Event the turn waits for: those asked who still have the CP."""
    e = cos.get("event") or {}
    if cos.get("stage") != "player" or e.get("neutralized"):
        return []
    return [f for f in e.get("ask") or [] if int((cos.get("cp") or {}).get(f) or 0) >= NULLIFY_COST]


def _played(cos: dict, card: Optional[int]) -> dict:
    """The entry of this turn's Main Event (no ``card``, or its id) or of a Response card."""
    e = cos.get("event") or {}
    if card is None or card == e.get("id"):
        return e
    r = next((r for r in cos.get("responses") or [] if r.get("id") == card), None)
    if r is None:
        raise ValueError("That card was not played this turn")
    return r


def let_it_be(gv: dict, faction: str, card: Optional[int] = None) -> List[str]:
    """An answer to the question: the card is not neutralized by this power."""
    e = _played(_cos(gv), card)
    if faction not in (e.get("ask") or []):
        raise ValueError(f"{_label(faction)} is not asked about it")
    e["ask"] = [f for f in e["ask"] if f != faction]
    return [f"{_label(faction)} does not neutralize {e.get('name') or 'the event'}"]


def close_question(gv: dict) -> List[str]:
    """The moderator goes on without the answers that are missing."""
    cos = _cos(gv)
    out = waiting(cos)
    if not out:
        raise ValueError("No one is being waited for")
    cos["event"]["ask"] = []
    return [f"The moderator goes on without the answer of {', '.join(_label(f) for f in out)}: the event is not neutralized"]


def neutralize(gv: dict, faction: str, how: str, card: Optional[int] = None,
               seated: Optional[List[str]] = None) -> Tuple[List[str], Optional[int]]:
    """Neutralize this turn's Main Event, or a Response card played in it (Daniel Hartsig,
    31 Dec 2026, Command Points and Main Events):
      "cp"    any player pays 20 CP: a card that is not mandatory;
      either  the dominant player, whose event cannot be resolved because its conditions do
              not exist, must neutralize it, a mandatory one too: with 20 CP ("cp"), or
              letting every other player gain 5 CP ("gift").
    A proxy's event falls to the ruling player. Returns the journal lines and the card's id."""
    cos = _cos(gv)
    e = _played(cos, card)
    main = card is None or card == (cos.get("event") or {}).get("id")
    if main:
        _need(cos, "player")
        if not cos.get("revealed"):
            raise ValueError("Reveal the Main Event first")
    if e.get("neutralized") or main and cos.get("neutralized"):
        raise ValueError("It has been neutralized already" if not main else "This turn's event has been neutralized")
    dom = cos.get("dominant")
    lead = main and faction == (dom if seated is None or dom in seated else cos.get("ruling"))
    name = e.get("name") or "the event"
    if how not in ("cp", "gift"):
        raise ValueError("Neutralize with cp or gift")
    if how == "gift" and not lead:
        raise ValueError(f"Only {_label(dom)}, the dominant player, may give 5 CP to the others, for the Main Event of the turn")
    if not lead and main and not e:
        raise ValueError(f"{_label(dom)} revealed this turn's event")            # a turn begun before 31 Dec 2026
    if not lead and e.get("mandatory"):
        raise ValueError(f"{name} is mandatory: only the dominant player neutralizes it, when its conditions do not exist")
    if how == "cp":
        cp = int(cos["cp"].get(faction, 0))
        if NULLIFY_COST > cp:
            raise ValueError(f"Neutralizing costs {NULLIFY_COST} CP and you have {cp} CP")
        cos["cp"][faction] = cp - NULLIFY_COST
        line = f"{_label(faction)} neutralizes {name} by expending {NULLIFY_COST} CP"
    else:
        for f in cos.get("order") or COS.ORDER:
            if f != dom and (seated is None or f in seated):
                cos["cp"][f] = int(cos["cp"].get(f, 0)) + PASS_GAIN
        line = f"{_label(faction)} neutralizes {name}: every other player gains {PASS_GAIN} CP"
    if e:
        e.update(neutralized={"by": faction, "how": how}, ask=[])
    if main:
        cos["neutralized"] = how
    return [line], e.get("id")


def _next(cos: dict, f: str) -> str:
    order = cos["order"]
    return order[(order.index(f) + 1) % len(order)]


def _hand_over(cos: dict, f: str) -> None:
    """The Acting Player token goes to this power, who has called no council yet."""
    cos.update(active=f, acted=False)


def council_cost(tokens: dict) -> int:
    """2 CP per expended council token, the one this council expends too: 2, 4, 6, 8."""
    return COUNCIL_STEP * (1 + sum(1 for v in tokens.values() if v != "ready"))


def council_places(gv: dict, faction: str) -> List[str]:
    """The minor powers this power may put a council token on: those it can act with (the
    Relationship Board: neutral or better relations and not another's vassal) that have no
    council token on them."""
    st, taken = REL.state(gv), {m for on in (_cos(gv).get("council_on") or {}).values() for m in on.values()}
    return [m for m in REL.MINORS if m not in taken and REL.can_act(st, faction, m)]


def act(gv: dict, faction: str, council: str, on: Optional[str] = None) -> Tuple[List[str], int]:
    """A council: pay 2 CP per expended council token (this one too), expend the token and
    put it on a minor power. The council is then carried out on the board; the Acting Player
    token stays until "Next" (Daniel Hartsig, 31 Dec 2026). ``on`` None: no minor power, the
    council of the power and its vassals. Returns (lines, cost)."""
    cos = _cos(gv)
    _need(cos, "player")
    _active_check(cos, faction)
    if cos.get("acted"):
        raise ValueError("You have called your council: press Next when it is done")
    tokens = cos.setdefault("council", {}).setdefault(faction, {c: "ready" for c in COS.COUNCIL})
    if council not in COS.COUNCIL:
        raise ValueError("The council tokens are " + ", ".join(COS.COUNCIL))
    if tokens.get(council) != "ready":
        raise ValueError(f"The {council} council token is spent: refresh it first (15 CP)")
    if on is not None and on not in council_places(gv, faction):
        if on not in REL.MINORS:
            raise ValueError("A council token goes on a minor power")
        holder = next((f for f, m in (cos.get("council_on") or {}).items() if on in m.values()), None)
        raise ValueError(f"{REL.label(on)} has a council token of {_label(holder)} on it" if holder
                         else f"{_label(faction)} cannot act with {REL.label(on)}: neutral or better relations, and not another power's vassal")
    cost = council_cost(tokens)
    cp = int(cos["cp"].get(faction, 0))
    if cost > cp:
        raise ValueError(f"Calling a council costs {cost} CP; you have {cp}")
    cos["cp"][faction] = cp - cost
    tokens[council] = "spent"
    if on is not None:
        places = dict(cos.get("council_on") or {})
        places[faction] = {**(places.get(faction) or {}), council: on}
        cos["council_on"] = places
    cos["acted"] = True
    return [f"{_label(faction)} calls a {council} council ({cost} CP)" + (f" with {REL.label(on)}" if on else "")], cost


def _begin_interim(cos: dict, seated: Optional[List[str]]) -> List[str]:
    """The interim begins: Bureaucratic Upkeep gives each player 5 CP."""
    cos.update(stage="interim", active=None, acted=False, interim_done=[],
               interim_steps=interim_steps(int(cos.get("turn_in_year") or 1)))
    players = [f for f in cos.get("order") or COS.ORDER if seated is None or f in seated]
    for f in players:
        cos["cp"][f] = int(cos["cp"].get(f, 0)) + UPKEEP_GAIN
    return [f"Interim of turn {cos['turn_in_year']}: {COS.SEASONS[cos['turn_in_year']]}",
            f"Bureaucratic Upkeep: each player gains {UPKEEP_GAIN} CP"]


def pass_(gv: dict, faction: str, seated: Optional[List[str]] = None) -> List[str]:
    cos = _cos(gv)
    _need(cos, "player")
    _active_check(cos, faction)
    if faction == cos["dominant"]:
        if cos.get("acted"):
            raise ValueError("You have called a council: press Next, and pass when the token is back with you")
        cos["cp"][faction] = int(cos["cp"].get(faction, 0)) + PASS_GAIN
        return [f"{_label(faction)}, the dominant player, passes and gains {PASS_GAIN} CP"] + _begin_interim(cos, seated)
    cos["passed"] = cos.get("passed", []) + [faction]
    _hand_over(cos, _next(cos, faction))
    return [f"{_label(faction)} passes", f"{_label(cos['active'])} is the Acting Player"]


def next_(gv: dict, faction: str) -> List[str]:
    """"Next": the Acting Player token goes to the next in the turn order. The Dominant Player's
    Next is not a pass: only their Pass ends the phase (Daniel Hartsig, 30 Dec 2026)."""
    cos = _cos(gv)
    _need(cos, "player")
    _active_check(cos, faction)
    _hand_over(cos, _next(cos, faction))
    return [f"{_label(cos['active'])} is the Acting Player"]


def _active_check(cos: dict, faction: str) -> None:
    if not cos.get("revealed"):
        raise ValueError(f"First {_label(cos['dominant'])} reveals the Main Event of the turn")
    if faction != cos.get("active"):
        raise ValueError(f"{_label(cos.get('active'))} is the Acting Player")
    if waiting(cos):
        raise ValueError(f"First {', '.join(_label(f) for f in waiting(cos))} must say whether they neutralize the Main Event")


def end_interim(gv: dict, seated: Optional[List[str]] = None) -> List[str]:
    cos = _cos(gv)
    _need(cos, "interim")
    t = int(cos.get("turn_in_year") or 1)
    if t < 6:
        _begin_turn(cos, t + 1)
        return [_turn_line(cos, seated)]
    cos.update(stage="year_end", active=None)
    return ["The year is over: the next CASTLE turn is the New Year"]


def refresh_council(gv: dict, faction: str, council: str, cost: Optional[int] = None) -> List[str]:
    """Refresh a council token: 15 CP (Actions, Command Points 3), or 5 CP
    during the interim (Bureaucratic Upkeep)."""
    cos = _cos(gv)
    if cost is None:
        cost = UPKEEP_REFRESH if cos.get("stage") == "interim" else REFRESH_COST
    tokens = cos.setdefault("council", {}).setdefault(faction, {c: "ready" for c in COS.COUNCIL})
    if tokens.get(council) == "ready":
        raise ValueError(f"The {council} council token is ready")
    cp = int(cos["cp"].get(faction, 0))
    if cost > cp:
        raise ValueError(f"Refreshing a council token costs {cost} CP; you have {cp}")
    cos["cp"][faction] = cp - cost
    tokens[council] = "ready"
    on = ((cos.get("council_on") or {}).get(faction) or {}).get(council)       # back from its minor power, open again
    if on:
        cos["council_on"] = {**cos["council_on"], faction: {c: m for c, m in cos["council_on"][faction].items() if c != council}}
    return [f"{_label(faction)} refreshes the {council} council token ({cost} CP)"
            + (f": it comes back from {REL.label(on)}" if on else "")]


def toggle_step(gv: dict, i: int) -> Tuple[List[str], bool]:
    """Tick (or untick) a step of the interim, for everyone to see."""
    cos = _cos(gv)
    _need(cos, "interim")
    steps = cos.get("interim_steps") or interim_steps(int(cos.get("turn_in_year") or 1))    # as the interim began
    if not isinstance(i, int) or not 0 <= i < len(steps):
        raise ValueError("No such step")
    done = list(cos.get("interim_done") or [])
    on = i not in done
    cos["interim_done"] = sorted(done + [i]) if on else [x for x in done if x != i]
    return [("Done: " if on else "Not done: ") + steps[i].split(":")[0]], on


def offboard(gv: dict, dice: Callable[[int, int], List[int]]) -> Tuple[List[str], Dict[str, dict]]:
    """Year End, Off-board Support: (2d6 - 8) x 10 for Byzantium and the
    Fatimids, (1d6 - 3) x 10 for the others (Guidebook v20270101), into each major power's treasury. A treasury
    cannot go below 0: a power that owes more than it holds goes to 0 and
    suffers CIVIL WAR (Daniel Hartsig, 4 Dec 2026)."""
    cos = _cos(gv)
    _need(cos, "interim")
    if int(cos.get("turn_in_year") or 0) != 6:
        raise ValueError("Off-board Support is part of the Year End interim (turn 6)")
    if cos.get("offboard_done"):
        raise ValueError("Off-board Support has been rolled this year")
    tr = cos.setdefault("treasury", {})
    out, lines = {}, []
    for f in COS.ORDER:
        n, less = OFFBOARD.get(f, (1, 3))
        rolled = [int(x) for x in dice(n, 6)]
        d = sum(rolled)
        amount = (d - less) * 10
        before = int(tr.get(f) or 0)
        after = max(0, before + amount)
        tr[f] = after
        owed = max(0, -(before + amount))
        out[f] = {"die": d, "dice": rolled, "amount": amount, "before": before, "after": after, "owed": owed,
                  "civil_war": bool(owed)}
        lines.append(f"{_label(f)} {'+'.join(map(str, rolled))}: {amount:+d} econ ({before} → {after})" + (f", {owed} short" if owed else ""))
    cos["offboard_done"] = True
    war = [f"{_label(f)} cannot pay {v['owed']} econ: the treasury stops at 0 and {_label(f)} suffers CIVIL WAR "
           "(Guidebook, Civil War: resolve it on the board)" for f, v in out.items() if v["owed"]]
    return ["Off-board Support: " + "; ".join(lines)] + war, out


def mine(gv: dict, faction: str) -> dict:
    """What only this power sees: its bid and its face-down Main Event."""
    sec = gv.get(SECRET) or {}
    return {"bid": (sec.get("bids") or {}).get(faction),
            "ruling_bid": (sec.get("ruling_bids") or {}).get(faction),
            "main": (sec.get("main") or {}).get(faction)}


def public_copy(gv: dict) -> dict:
    return copy.deepcopy(gv.get("cos") or {})
