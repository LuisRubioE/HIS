"""TM-074 Espionage, first option: the rules.

"Play just before the Headline Event Segment to review the cards in an
opponent's hand. Select and keep one of these cards; in exchange give this
Espionage card to your opponent. That player must play it either for CP
during their first impulse or as a card to accompany their headline event."

- The holder is asked in private, before the Headlines (in the Diplomacy
  Phase, or on Turn 1 before the Headlines), whether he will use it and
  against whom. He can change his mind until it is executed.
- When nothing else holds the Headlines back, a 'yes' is announced and run:
  the holder sees the target's hand, keeps one card (not a Home card) and
  the target receives Espionage.
- The target may then play that Espionage only for CP or as the support
  card of his headline, never as an event.

State: game_variables.tm_esp_private (the decision; scrubbed from every API
response), tm_espionage (public once announced), tm_espionage_forced (the
instance the target must not play as an event).

These rules never touch the database: they read the game's variables from the
port (which looks like the game for ``game_variables``, ``current_turn``,
``game_type_code`` and ``status``) and ask it for the rest, in the order the
effects always happened (Port below; the database's is espionage_db.DbPort).
A refused action raises ValueError, with the message players have always seen.
"""
from typing import List, Optional, Protocol

ESPIONAGE = "TM-074"
PRIVATE = "tm_esp_private"
ORDER = ("muslim", "portugal", "spain", "france")


class Port(Protocol):
    """What the Espionage rules ask of the game. A hand card is a dict: id,
    name, nid, cp, deck_type, home (a Home card)."""
    game_type_code: str
    status: str

    @property
    def game_variables(self) -> dict: ...
    @property
    def current_turn(self) -> Optional[int]: ...
    def save_gv(self, gv: dict) -> None: ...
    def log(self, uid, uname: str, action_type: str, data: dict) -> None: ...
    def has_player(self, faction: str) -> bool: ...
    def espionage_card(self) -> Optional[int]: ...
    def espionage_holder(self) -> Optional[str]: ...
    def holds(self, card_id: int, faction: str) -> bool: ...
    def hand(self, faction: str) -> List[dict]: ...
    def exchange(self, taken_id: int, taker: str, given_id: int, receiver: str) -> None: ...
    def discard(self, card_id: int) -> None: ...
    def headlines_open(self) -> bool: ...
    def diplomacy_done(self) -> bool: ...


def holder(port: Port) -> Optional[str]:
    """The faction holding Espionage now (before the Headlines), if any."""
    return port.espionage_holder()


def _turn(game):
    return game.current_turn or 1


def _public(game) -> Optional[dict]:
    st = (game.game_variables or {}).get("tm_espionage")
    return st if isinstance(st, dict) and st.get("turn") == _turn(game) else None


def _decision(game, faction) -> Optional[dict]:
    rec = ((game.game_variables or {}).get(PRIVATE) or {})
    rec = rec if rec.get("turn") == _turn(game) and rec.get("faction") == faction else None
    return rec


def window_open(port: Port) -> bool:
    """Before this turn's Headlines, and only once the turn's cards are dealt."""
    return port.game_type_code == "tm" and port.status == "active" and not port.headlines_open()


def ask_now(port: Port) -> bool:
    """When the holder is asked: in the War Segment (the declarations of war,
    which come just before the Headlines), or on Turn 1, which has no
    Diplomacy Phase, before the Headlines."""
    if not window_open(port):
        return False
    if _turn(port) == 1:
        return True
    st = (port.game_variables or {}).get("tm_dipl") or {}
    return st.get("turn") == _turn(port) and st.get("stage") in ("war", "done")


def decide(port: Port, faction: str, use: bool, target: Optional[str]) -> dict:
    if _public(port) or not window_open(port):
        raise ValueError("Too late to decide: the Headlines have come")
    if not ask_now(port):
        raise ValueError("Espionage is decided during the declarations of war")
    if holder(port) != faction:
        raise ValueError("You do not hold Espionage")
    if use and (target not in ORDER or target == faction or not port.has_player(target)):
        raise ValueError("Pick an opponent")
    gv = dict(port.game_variables or {})
    gv[PRIVATE] = {"turn": _turn(port), "faction": faction, "use": bool(use), "target": target if use else None}
    port.save_gv(gv)       # silent: nothing goes to the journal
    return view(port, faction)


def ready(port: Port) -> bool:
    """May the Headline Phase open? (no pending decision, no pending pick)"""
    if port.game_type_code != "tm":
        return True
    pub = _public(port)
    if pub:
        return pub.get("stage") == "done"
    # Everything before the Headlines must be over: on Turn 2+ the Diplomacy
    # Phase (the holder answered with his declarations of war), on Turn 1
    # every player's "ready for the Headlines" (the holder answered with it).
    # Never wait for the holder alone: that would tell everyone he exists.
    if not _rest_done(port):
        return False
    h = holder(port)
    if not h:
        return True
    dec = _decision(port, h)
    return not (dec and dec.get("use"))     # no answer means no


def maybe_run(port: Port, uid=None, uname="system") -> bool:
    """Called when only the Headlines are left: announce a 'yes'. True if it started."""
    if port.game_type_code != "tm" or not window_open(port) or _public(port) or not _rest_done(port):
        return False
    h = holder(port)
    dec = _decision(port, h) if h else None
    if not (dec and dec.get("use")):
        return False
    gv = dict(port.game_variables or {})
    gv["tm_espionage"] = {"turn": _turn(port), "stage": "pick", "by": h, "target": dec["target"]}
    port.save_gv(gv)
    port.log(uid, uname, "tm_espionage_played", {"faction": h, "target": dec["target"]})
    return True


def _takeable(c: dict) -> bool:
    return c["deck_type"] == "main" and not c["home"]


def pick(port: Port, faction: str, card_id: Optional[int], uid=None, uname="") -> dict:
    pub = _public(port)
    if not pub or pub.get("stage") != "pick" or pub.get("by") != faction:
        raise ValueError("Nothing to pick")
    esp = port.espionage_card()
    if not esp or not port.holds(esp, faction):
        raise ValueError("Espionage is no longer in your hand")
    target_hand = port.hand(pub["target"])
    if card_id is None:
        # nothing in that hand can be taken (only Home cards): no exchange
        if any(_takeable(c) for c in target_hand):
            raise ValueError("Pick one of the cards in that hand")
        port.discard(esp)
        gv = dict(port.game_variables or {})
        gv["tm_espionage"] = dict(pub, stage="done")
        gv.pop(PRIVATE, None)
        port.save_gv(gv)
        port.log(uid, uname, "tm_espionage_taken", {
            "faction": faction, "target": pub["target"], "nothing": True})
        return view(port, faction)
    inst = next((c for c in target_hand if c["id"] == card_id), None)
    if not inst or not _takeable(inst):
        raise ValueError("Pick one of the cards in that hand (not a Home card)")
    port.exchange(inst["id"], faction, esp, pub["target"])
    gv = dict(port.game_variables or {})
    gv["tm_espionage"] = dict(pub, stage="done")
    gv["tm_espionage_forced"] = {"turn": _turn(port), "faction": pub["target"], "instance_id": esp}
    gv.pop(PRIVATE, None)
    port.save_gv(gv)
    # the journal is public: which card was taken stays between the two
    port.log(uid, uname, "tm_espionage_taken", {
        "faction": faction, "target": pub["target"]})
    return view(port, faction)


def forced_instance(game) -> Optional[int]:
    f = (game.game_variables or {}).get("tm_espionage_forced") or {}
    return f.get("instance_id") if f.get("turn") == _turn(game) else None


def view(port: Port, me: Optional[str]) -> dict:
    out = {"open": window_open(port), "public": _public(port)}
    h = holder(port)
    if _turn(port) == 1 and out["open"] and not out["public"]:
        players = [f for f in ORDER if port.has_player(f)]
        done = _t1_ready(port)
        out["t1"] = {"players": players, "ready": [f for f in players if f in done],
                     "me_ready": bool(me and me in done)}
        if me and h == me and me not in done:
            out["t1"]["espionage"] = {"opponents": [f for f in players if f != me]}
    pub = out["public"]
    if pub and pub.get("stage") == "pick" and me == pub.get("by"):
        out["hand"] = [{"id": c["id"], "name": c["name"], "nid": c["nid"], "cp": c["cp"], "home": c["home"]}
                       for c in port.hand(pub["target"]) if c["deck_type"] == "main"]
    fid = forced_instance(port)
    if fid and me and ((port.game_variables or {}).get("tm_espionage_forced") or {}).get("faction") == me:
        if port.holds(fid, me):
            out["forced"] = True
    return out


def _t1_ready(game) -> list:
    r = (game.game_variables or {}).get("tm_t1_ready") or {}
    return list(r.get("players") or []) if r.get("turn") == 1 else []


def t1_ready(port: Port, faction: str, espionage: Optional[dict], uid=None, uname="") -> dict:
    """Turn 1: each player confirms he is ready for the Headlines; the holder
    of Espionage gives his answer with it, so his turn looks like the others'."""
    if _turn(port) != 1 or not window_open(port) or _public(port):
        raise ValueError("Nothing to confirm now")
    if faction in _t1_ready(port):
        # a second tap (or a retry on a slow phone) neither logs again nor changes
        # the Espionage answer, which "cannot be changed later"
        return view(port, faction)
    if holder(port) == faction:
        e = espionage or {}
        use = bool(e.get("use"))
        decide(port, faction, use, e.get("target") if use else None)
    gv = dict(port.game_variables or {})
    done = _t1_ready(port)
    if faction not in done:
        done.append(faction)
    gv["tm_t1_ready"] = {"turn": 1, "players": done}
    port.save_gv(gv)
    port.log(uid, uname, "tm_t1_ready", {"faction": faction})
    maybe_run(port, uid, uname)
    return view(port, faction)


def _rest_done(port: Port) -> bool:
    """Is everything before the Headlines over (the Diplomacy Phase, or on
    Turn 1 every player ready)?"""
    if _turn(port) == 1:
        return all(f in _t1_ready(port) for f in ORDER if port.has_player(f))
    return port.diplomacy_done()
