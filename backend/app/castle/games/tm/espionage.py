"""TM-074 Espionage, first option: the rules.

"Play just before the Headline Event Segment to review the cards in an
opponent's hand. Select and keep one of these cards; in exchange give this
Espionage card to your opponent. That player must play it either for CP
during their first impulse or as a card to accompany their headline event."

- The moderator's ruling of 17 Dec 2026: the holder plays it during the Headline
  Phase, before the cards are revealed (the reveal waits for every player, the
  holder too). His Headline and the target's, if already chosen, go back to their
  hands; the holder sees the target's hand and keeps one card (not a Home card);
  the target receives Espionage; both then choose their Headline. The play is
  public, and anyone may still change his choice until everyone has submitted.
  No "ready" step on Turn 1, no private question in the Diplomacy Phase.
- The target may then play that Espionage only for CP or as the support card
  of his headline, never as an event.

State: game_variables.tm_esp_private (the old private decision, cleared; scrubbed from every API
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
    def headlines_pending(self) -> bool: ...
    def return_submission(self, faction: str) -> bool: ...
    def diplomacy_done(self) -> bool: ...


def holder(port: Port) -> Optional[str]:
    """The faction holding Espionage now (before the Headlines), if any."""
    return port.espionage_holder()


def _turn(game):
    return game.current_turn or 1


def _public(game) -> Optional[dict]:
    st = (game.game_variables or {}).get("tm_espionage")
    return st if isinstance(st, dict) and st.get("turn") == _turn(game) else None


def window_open(port: Port) -> bool:
    """The Headline Phase of this turn takes its cards (not yet revealed)."""
    return port.game_type_code == "tm" and port.status == "active" and port.headlines_pending()


def _opponents(port: Port, faction: str) -> List[str]:
    return [f for f in ORDER if f != faction and port.has_player(f)]


def can_play(port: Port, faction: Optional[str]) -> bool:
    """This player holds Espionage and may play it now (once a turn)."""
    return bool(faction) and window_open(port) and not _public(port) and holder(port) == faction


def play(port: Port, faction: str, target: Optional[str], uid=None, uname="") -> dict:
    if not window_open(port):
        raise ValueError("Espionage is played in the Headline Phase, before the cards are revealed")
    if _public(port):
        raise ValueError("Espionage has already been played this turn")
    if holder(port) != faction:
        raise ValueError("You do not hold Espionage")
    if target not in _opponents(port, faction):
        raise ValueError("Pick an opponent")
    back = [f for f in (faction, target) if port.return_submission(f)]
    gv = dict(port.game_variables or {})
    gv["tm_espionage"] = {"turn": _turn(port), "stage": "pick", "by": faction, "target": target}
    gv.pop(PRIVATE, None)
    port.save_gv(gv)
    port.log(uid, uname, "tm_espionage_played", {"faction": faction, "target": target, "returned": back})
    return view(port, faction)


def submission_problem(port: Port, faction: str) -> Optional[str]:
    """Why this player may not submit his Headline now (None: he may)."""
    pub = _public(port)
    if pub and pub.get("stage") == "pick" and faction in (pub.get("by"), pub.get("target")):
        return f"Espionage first: {pub['by'].title()} keeps a card from {pub['target'].title()}'s hand"
    return None


def ready(port: Port) -> bool:
    """May the Headline Phase open? Turn 1 at once; later, once the Diplomacy
    Phase is over (and an Espionage of the old way, before the Headlines, is done)."""
    if port.game_type_code != "tm":
        return True
    pub = _public(port)
    if pub and pub.get("stage") == "pick" and not port.headlines_open():
        return False
    return _rest_done(port)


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
    if can_play(port, me):
        out["can_play"] = {"opponents": _opponents(port, me)}
    pub = out["public"]
    if pub and pub.get("stage") == "pick" and me == pub.get("by"):
        out["hand"] = [{"id": c["id"], "name": c["name"], "nid": c["nid"], "cp": c["cp"], "home": c["home"]}
                       for c in port.hand(pub["target"]) if c["deck_type"] == "main"]
    fid = forced_instance(port)
    if fid and me and ((port.game_variables or {}).get("tm_espionage_forced") or {}).get("faction") == me:
        if port.holds(fid, me):
            out["forced"] = True
    return out


def _rest_done(port: Port) -> bool:
    """Is everything before the Headlines over? (Turn 1 has no Diplomacy Phase.)"""
    if _turn(port) == 1:
        return True
    return port.diplomacy_done()
