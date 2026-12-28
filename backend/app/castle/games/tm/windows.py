"""TM card windows: who is asked (the owner's decision, 21 November 2026,
after PR 4a: a private setting per player, like Witchcraft's).

Each window of a move into the enemy (engagement.py) and of its battle
(battle.py) is open to the players the rule or the card allows. Asking all
of them every time made the table wait on every move next to an enemy. Now
each player says, in private and ahead of time, per group of windows:

  held   ask me only when I hold a card that fits (the default);
  ask    always ask me (to bluff: a pause then says nothing about my hand);
  never  never ask me.

A window waits only for those who want to be asked; when nobody does, it
closes at once, as if everybody had passed. While a window is open the
public game state does not say who it waits for (schemas._scrub_game_variables
hides it); each player learns only whether they themselves are asked
(GET .../tm/engagement/mine). The decisions that are a player's own (whether
to intercept, avoid battle, charge, the losses, the retreat) are always asked.

The owner's decision of 11 December 2026: every group starts at never, and a
group may carry finer conditions ("when"): a list of rules, any of which is
enough; each rule asks all of its parts at once:

  movers     the players whose move it is (Portugal moves);
  to         the spaces or Sea Zones it goes into (someone moves to Gibraltar);
  mine       it goes into a space of mine or my ally's (controlled by us, or
             with our units in it);
  min_units  its formation has more than N units;
  fight      Boarding and Capture: only just before a naval combat, not at every other
             moment its card allows (a table's request, 28 Dec 2026).

With "held" the window then asks when I hold a fitting card and a rule holds;
with "ask", whenever a rule holds. A player who holds a fitting card in a group
set to never is warned (alerts), in private.
"""
import hashlib
import json
from typing import Callable, Dict, List, Optional

PRIVATE_KEY = "tm_window_cfg"
MODES = ("held", "ask", "never")
DEFAULT = "never"
PLAYERS = ("muslim", "portugal", "spain", "france")
MAX_RULES = 12
COMBAT = ("TM-042", "TM-043", "TM-044", "TM-045", "TM-046")
# window step -> (group, the cards that fit)
WINDOWS: Dict[str, tuple] = {
    "rains": ("rains", ("TM-059",)),
    "ambush": ("ambush", ("TM-048",)),
    "organized": ("organized", ("TM-054",)),
    "pursuit": ("pursuit", ("TM-050",)),
    "b_resp": ("before_battle", ("TM-053", "TM-061")),
    "b_cancel": ("cancel", ("TM-048", "TM-062")),
    "b_after": ("leadership", ("TM-051",)),
    "b_pursuit": ("pursuit", ("TM-050",)),
    "b_catt": ("combat", COMBAT),
    "b_cdef": ("combat", COMBAT),
    # the assault (assault.py)
    "a_rains": ("rains", ("TM-059",)),
    "a_resp": ("before_battle", ("TM-053", "TM-061")),
    "a_cancel": ("cancel", ("TM-048", "TM-062")),
    "a_alhambra": ("alhambra", ("TM-001",)),
    "a_after": ("after_assault", ("TM-051", "TM-052")),
    "a_sack": ("sack", ("TM-056",)),
    "a_catt": ("combat", ("TM-042", "TM-046")),
    "a_cdef": ("combat", ("TM-042", "TM-044", "TM-046")),
    # a naval move (naval.py)
    "n_rains": ("rains", ("TM-059",)),
    "n_fog_i": ("sea_fog", ("TM-057",)),
    "n_fog_a": ("sea_fog", ("TM-057",)),
    "n_catt": ("combat", ("TM-042",)),
    "n_cdef": ("combat", ("TM-042",)),
    "n_cancel": ("cancel", ("TM-062",)),
    "n_adm_before": ("admiralty", ("TM-047",)),
    "n_after": ("admiralty", ("TM-047",)),
    # piracy (piracy.py)
    "p_rains": ("rains", ("TM-059",)),
    "x_rains": ("rains", ("TM-059",)),
    # before an impulse begins (deck_engine.tm_open_gate; the owner's request of 14 Dec 2026):
    # the moment between two impulses, which stands for "at any moment" too
    "i_gate": ("impulse_start", ("TM-058", "TM-060")),
    "i_merc": ("mercenary", ("TM-061",)),
    "i_assault": ("immediate_assault", ("TM-052", "TM-055")),
    "i_board": ("boarding", ("TM-049",)),
    "i_nobles": ("nobles", ("TM-053",)),
    # before the naval combats of a Sea Zone (naval.py): "playable even before a naval combat" (TM-049)
    "n_board": ("boarding", ("TM-049",)),
    # Tanto Monta, Monta Tanto played to retrieve a card (events._tanto_retrieve)
    "t_crown": ("crown", ("TM-008",)),
}
# The steps of the moment before an impulse, one per group (deck_engine.tm_open_gate)
GATE_STEPS = ("i_gate", "i_merc", "i_assault", "i_board", "i_nobles")
# The cards played "at any moment": also after every action of the impulse under way
# (deck_engine.tm_open_action_moment; the owner's ruling of 14 Dec 2026)
ANY_MOMENT_STEPS = ("i_merc", "i_assault", "i_board", "i_nobles")
# A group only one player can ever use (a Home card)
ONLY = {"crown": "france", "alhambra": "muslim"}
# A group's mode before the player chooses: never (11 Dec 2026), but France was always
# asked for The Power of the Crown before it had a setting, and it is a Home card
# (28 Dec 2026) the Alhambra too: everybody knows whether the Muslim holds it, so asking him tells nothing
GROUP_DEFAULT = {"crown": "held", "alhambra": "held"}
# The parts of a condition that mean something for each group (the others: all four)
COND_PARTS = {"impulse_start": ("movers",), "mercenary": ("movers",), "immediate_assault": ("movers",),
              "boarding": ("fight", "movers"), "nobles": ("movers",), "crown": (), "alhambra": ("movers", "to", "min_units")}
GROUPS = {
    "rains": "Torrential Rains, before any roll: another player's land move (any, into the enemy or not), naval move, naval transport, assault or piracy",
    "ambush": "Ambush, after a failed interception",
    "organized": "Organized Retreat, after a failed avoid battle",
    "pursuit": "Cavalry Pursuit, after avoid battle or a battle won",
    "before_battle": "Nobles Return Home or Mercenary Militias, before a battle (Mercenary Militias also from your hand at any other time)",
    "cancel": "Ambush or Witchcraft, against a Combat card just played",
    "leadership": "Leadership, after the roll of a battle of mine",
    "alhambra": "The Alhambra of Granada, after the roll of an assault on your Nasrids that has hits",
    "after_assault": "Leadership or Master of Siege Artillery, after an assault roll",
    "sack": "Sack, after taking a space by assault",
    "sea_fog": "Sea Fog, after a naval interception or a failed naval avoid battle",
    "admiralty": "Admiralty, before (for the Nasrid) or after the roll of a naval combat",
    "impulse_start": "Strategic Foresight or Holy Inquisition, before another player's impulse begins",
    "mercenary": "Mercenary Militias at any other moment: before each impulse begins and after every action of another player (in a battle: the group of Nobles Return Home)",
    "immediate_assault": "Master of Siege Artillery (second option) or Sabotaged Port Entrance, an immediate assault: before each impulse and after every action of another player, while a siege allows one",
    "boarding": "Boarding and Capture: before each impulse and after every action of another player, while an opponent's Nao or squadron shares a zone with yours; and before a naval combat there",
    "nobles": "Nobles Return Home at any other moment: before each impulse begins and after every action of another player (in a battle: its own group)",
    "crown": "The Power of the Crown (second option): when Spain plays Tanto Monta, Monta Tanto to retrieve a card",
}

# The response cards whose pause is set elsewhere: Witchcraft has its own setting
# (against which cards, played by whom), offered while it is in the hand.
FROM_HAND = [
    {"nid": "TM-062", "name": "Witchcraft", "own_setting": True,
     "when": "Against a card another player plays: its own setting (which cards, played by whom), offered while you hold it; "
             "in the battle windows, the group of Ambush."},
]


# The turn each response card enters (the owner's card list): a catalogue loaded
# without it must not show them from Turn 1 (the owner's report of 14 Dec 2026).
ENTERS = {"TM-060": 2, "TM-061": 3, "TM-062": 3}
# A group's label while one of its cards is not yet in play
EARLY_LABEL = {"cancel": ("TM-062", "Ambush, against a Combat card just played"),
               "before_battle": ("TM-061", "Nobles Return Home, before a battle"),
               "impulse_start": ("TM-060", "Strategic Foresight, before another player's impulse begins")}


def entering(from_turn: Dict[str, int]) -> Dict[str, int]:
    out = dict(from_turn or {})
    for c, t in ENTERS.items():
        out[c] = max(int(out.get(c) or 1), t)
    return out


def labels(turn: int, from_turn: Dict[str, int]) -> Dict[str, str]:
    ft = entering(from_turn)
    return {g: (EARLY_LABEL[g][1] if g in EARLY_LABEL and turn < ft.get(EARLY_LABEL[g][0], 1) else lbl)
            for g, lbl in GROUPS.items()}


def from_hand(player: str, turn: int, from_turn: Dict[str, int]) -> List[dict]:
    """FROM_HAND for this player, with the turn each card comes into play."""
    out = []
    from_turn = entering(from_turn)
    for c in FROM_HAND:
        if c.get("only") and c["only"] != player:
            continue
        out.append(dict(c, from_turn=int(from_turn.get(c["nid"]) or 1), now=turn >= int(from_turn.get(c["nid"]) or 1)))
    return out


def group_from_turn(from_turn: Dict[str, int]) -> Dict[str, int]:
    """The first turn any card of each group is in play."""
    gc = group_cards()
    from_turn = entering(from_turn)
    return {g: min([int(from_turn.get(c) or 1) for c in cards] or [1]) for g, cards in gc.items()}
# The owner's decision of 12 December 2026: the Combat cards are not response
# cards; they have their own step in every battle, and both sides are always
# asked there, whatever they hold. Not a setting, so no alert either. Except a
# player whose hand is empty or holds only their Home Card: no pause for them.
ALWAYS = {"combat": "Combat cards, in a battle of mine (always asked)"}
# The moderator's request of 17 Dec 2026: the Combat cards get a management of their
# own (Combat cards management), like the response cards. Its mode starts at "ask"
# (asked in every battle, as before); a player may choose "held" (only when I hold a
# Combat card that fits) or "never", and conditions: the response cards' parts and
# two more, the side I fight on and the Combat cards I hold.
COMBAT_GROUP = "combat_cards"   # not "combat": a "never" stored there before 12 Dec 2026 must stay void
COMBAT_DEFAULT = "ask"
COMBAT_PARTS = ("movers", "to", "mine", "min_units", "side", "cards")
COMBAT_LABEL = "Combat cards, at the step of each battle where they are declared (yours as attacker or defender)"
SIDES = ("att", "def")


def combat_entry(gv: dict, player: str) -> tuple:
    raw = _raw(gv, player).get(COMBAT_GROUP)
    if isinstance(raw, dict):
        mode = raw.get("mode")
        return (mode if mode in MODES else COMBAT_DEFAULT), clean_rules(raw.get("when"))
    return (raw if raw in MODES else COMBAT_DEFAULT), []


def _side(step: str) -> Optional[str]:
    return "att" if step.endswith("catt") else "def" if step.endswith("cdef") else None


def is_window(st: Optional[dict]) -> bool:
    return bool(st) and st.get("step") in WINDOWS


def _raw(gv: dict, player: str) -> dict:
    raw = ((gv or {}).get(PRIVATE_KEY) or {}).get(player)
    return raw if isinstance(raw, dict) else {}


def _entry(raw, group: Optional[str] = None) -> tuple:
    """A stored group: a bare mode (before 11 December 2026) or {"mode", "when"}."""
    dflt = GROUP_DEFAULT.get(group or "", DEFAULT)
    if isinstance(raw, dict):
        mode = raw.get("mode")
        return (mode if mode in MODES else dflt), clean_rules(raw.get("when"))
    return (raw if raw in MODES else dflt), []


def groups_for(player: str) -> Dict[str, str]:
    """The groups this player can use (not another player's Home card)."""
    return {g: lbl for g, lbl in GROUPS.items() if ONLY.get(g, player) == player}


def config(gv: dict, player: str) -> Dict[str, str]:
    raw = _raw(gv, player)
    return {g: _entry(raw.get(g), g)[0] for g in GROUPS}


def conditions(gv: dict, player: str) -> Dict[str, list]:
    raw = _raw(gv, player)
    return {g: _entry(raw.get(g), g)[1] for g in GROUPS}


def clean_rule(r) -> Optional[dict]:
    """One rule as stored: only the parts it sets; None when it sets nothing."""
    if not isinstance(r, dict):
        return None
    out: dict = {}
    movers = sorted({p for p in (r.get("movers") or []) if p in PLAYERS})
    if movers:
        out["movers"] = movers
    to = sorted({s for s in (r.get("to") or []) if isinstance(s, str) and 0 < len(s) <= 64})[:40]
    if to:
        out["to"] = to
    if r.get("mine") is True:
        out["mine"] = True
    if r.get("fight") is True:
        out["fight"] = True
    side = r.get("side")
    if side in ("att", "def"):
        out["side"] = side
    cards = sorted({c for c in (r.get("cards") or []) if c in COMBAT})
    if cards:
        out["cards"] = cards
    try:
        n = int(r.get("min_units") or 0)
    except (TypeError, ValueError):
        n = 0
    if 0 < n < 100:
        out["min_units"] = n
    return out or None


def clean_rules(rules) -> List[dict]:
    out = [c for c in (clean_rule(r) for r in (rules if isinstance(rules, list) else [])) if c]
    return out[:MAX_RULES]


def stored(mode: str, when) -> object:
    """What is saved for a group: the bare mode when it has no conditions."""
    rules = clean_rules(when)
    return {"mode": mode, "when": rules} if rules else mode


def _formation(st: dict) -> int:
    return sum(int(p.get("n") or 0) for p in (st.get("picks") or []) if isinstance(p, dict) and p.get("cls"))


def _ours(gv: dict, st: dict, player: str) -> bool:
    """The move goes into a space of this player's or an ally's: controlled by
    them, or with their units in it (a Sea Zone, a besieged space)."""
    from . import engagement as E
    from .actions import powers_of
    to = st.get("to")
    if not to:
        return False
    mine = powers_of(gv, player)
    side = lambda q: bool(q) and (E.power_player(gv, q) == player or q in mine or any(E.friendly(gv, p, q) for p in mine))
    try:
        if side(E.board(gv, int(st.get("turn") or 1)).controller(to)):
            return True
    except Exception:                       # a Sea Zone or an ocean: no control there
        pass
    return any(m.get("space") == to and m.get("kind") == "unit" and side(m.get("lent_to") or E._power(m)) for m in E._ms(gv))


def matches(gv: dict, st: dict, player: str, rule: dict) -> bool:
    if rule.get("movers") and st.get("mover") not in rule["movers"]:
        return False
    if rule.get("to") and st.get("to") not in rule["to"]:
        return False
    if rule.get("min_units") and _formation(st) <= int(rule["min_units"]):
        return False
    if rule.get("mine") and not _ours(gv, st, player):
        return False
    return not (rule.get("fight") and st.get("step") == "i_board")      # the pauses between actions; n_board: before the combat


def fits(step: str, player: str, side: Optional[str] = None) -> tuple:
    """The cards that answer this window for this player."""
    cards = WINDOWS[step][1]
    if step in ("b_catt", "b_cdef", "a_catt", "a_cdef"):
        out = [c for c in cards if not (c == "TM-044" and step in ("b_catt", "a_catt")) and not (c == "TM-045" and player == "muslim")]
        return tuple(out)
    if step == "a_alhambra" and player != "muslim":
        return ()
    return cards


def may_answer(st: dict, player: str) -> tuple:
    """fits, less the cards the window as it stands refuses this player: The Alhambra of Granada
    is for a Nasrid defender alone (asked of him alone), Leadership for a side in the battle (assault.answer)."""
    cards = fits(st["step"], player)
    b = st.get("battle")
    offered = (st.get("pending") or {}).get("cards")
    if st["step"] in ("b_cancel", "a_cancel") and offered is not None:       # Witchcraft: in the Action Phase only
        return tuple(c for c in cards if c in offered)
    if st["step"] != "a_after" or not b:
        return cards
    dfn = list((b.get("def") or {}).get("players") or [])
    sides = [(b.get("att") or {}).get("player")] + dfn
    if player in ((st.get("pending") or {}).get("led") or []):      # after his Surprise Attack: before the other roll only
        cards = tuple(c for c in cards if c != "TM-051")
    return tuple(c for c in cards if (offered is None or c in offered) and (c != "TM-051" or player in sides))


def matches_combat(gv: dict, st: dict, player: str, rule: dict, holds: Callable[[str, str], bool]) -> bool:
    if not matches(gv, st, player, rule):
        return False
    if rule.get("side") and _side(st["step"]) != rule["side"]:
        return False
    if rule.get("cards") and not any(c in fits(st["step"], player) and holds(player, c) for c in rule["cards"]):
        return False
    return True


def wants(gv: dict, st: dict, player: str, holds: Callable[[str, str], bool],
          has_cards: Optional[Callable[[str], bool]] = None) -> bool:
    step = st["step"]
    if WINDOWS[step][0] in ALWAYS:
        # 12 Dec 2026: no pause for a player with no card in hand, or only their Home Card
        if has_cards is not None and not has_cards(player):
            return False
        mode, when = combat_entry(gv, player)          # Combat cards management (17 Dec 2026)
        if mode == "never":
            return False
        if when and not any(matches_combat(gv, st, player, r, holds) for r in when):
            return False
        if mode == "ask":
            return True
        return any(holds(player, c) for c in fits(step, player))
    g = WINDOWS[step][0]
    if ONLY.get(g, player) != player:
        return False
    mode, when = _entry(_raw(gv, player).get(g), g)
    if mode == "never":
        return False
    # a Naval Move of several stacks (16.1): asked if any of them meets his conditions
    each = [dict(st, **x) for x in st["stacks"]] if step == "n_rains" and st.get("stacks") else [st]
    if when and not any(matches(gv, x, player, r) for r in when for x in each):
        return False
    if mode == "ask":
        return True
    return any(holds(player, c) for c in may_answer(st, player))


def replied(gv: dict, st: dict, player: str, nid: str, holds: Callable[[str, str], bool],
            has_cards: Optional[Callable[[str], bool]] = None) -> List[str]:
    """Who the window still waits for once this player has played nid into it: the others, and himself
    while he holds another of its cards he may play ("and/or", 15.1 step 7)."""
    played = st["battle"].setdefault("replied", {}).setdefault(player, [])
    played.append(nid)
    turn = int(st.get("turn") or 1)
    more = any(c not in played and turn >= ENTERS.get(c, 1) and holds(player, c) for c in may_answer(st, player)) \
        and wants(gv, st, player, holds, has_cards)
    return [p for p in st["waiting"] if p != player or more]


def screen(gv: dict, st: dict, holds: Callable[[str, str], bool],
           has_cards: Optional[Callable[[str], bool]] = None) -> List[str]:
    """Of those a window is open to, the ones who want to be asked."""
    return [p for p in (st.get("waiting") or []) if wants(gv, st, p, holds, has_cards)]


def group_cards() -> Dict[str, List[str]]:
    out: Dict[str, List[str]] = {g: [] for g in GROUPS}
    for g, cards in WINDOWS.values():
        if g in out:
            out[g] += [c for c in cards if c not in out[g]]
    return out


def alerts(gv: dict, player: str, hand: List[str]) -> List[dict]:
    """The response cards this player holds whose window is set to never:
    the game would not stop for them."""
    cfg, out = config(gv, player), []
    for g, cards in group_cards().items():
        # not the Alhambra nor the Power of the Crown: Home cards, held from the start, would warn all game long
        held = [c for c in cards if c in hand and (c != "TM-045" or player != "muslim") and c not in ("TM-001", "TM-008")]
        if held and cfg[g] == "never":
            out.append({"group": g, "label": GROUPS[g], "cards": held})
    return out


def question(st: Optional[dict]) -> Optional[str]:
    """What the sequence asks now, as a short mark the page sends back with the answer: an answer
    sent twice, or late, does not decide the next question (audit, 26 Dec 2026). Not who is still
    waited for: the others' answers do not change the question."""
    if not st or st.get("step") in (None, "done"):
        return None
    b = st.get("battle") or {}
    ask = {k: v for k, v in (st.get("pending") or {}).items() if k != "eligible"}
    mark = [st.get("id"), st.get("step"), ask, st.get("to"), [st.get(k) for k in ("ci", "ai", "k")], b.get("di"), b.get("cards"),
            st.get("loss_queue"), None if is_window(st) else st.get("waiting")]
    return hashlib.sha256(json.dumps(mark, sort_keys=True, default=str).encode()).hexdigest()[:12]


def public(st: Optional[dict], viewer=None) -> Optional[dict]:
    """The sequence as everybody may see it: an open window does not say who it waits for. The numbers
    of the resources aboard a Nao (x_keep) are its player's and the moderator's only (6.3; viewer:
    the reader's factions)."""
    q = question(st)
    if ((st or {}).get("pending") or {}).get("ask") == "x_keep" and not {st.get("mover"), "moderator"} & set(viewer or ()):
        st = dict(st, pending={k: v for k, v in st["pending"].items() if k != "ids"})
    if q is None:
        return st
    if not is_window(st):
        return dict(st, q=q)
    out = dict(st, q=q)
    out["waiting"] = []
    out["hidden_wait"] = True
    return out
