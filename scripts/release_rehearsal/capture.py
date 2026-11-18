"""Read every in-scope game through the HTTP API, as each of its seats.

The endpoint list follows what the SPA reads when a game is opened
(castle-app.js loadGameDetail and the panels it renders; castle-api.js), plus a
few views a player opens with one click. Only GETs: capturing never asks the
server to change anything (that a GET still wrote is checked separately, from
the database).

ENDPOINTS marked ``new_only`` exist only in the NEW code: they are read on the
new side and must answer without a server error, but there is nothing to
compare them with.
"""
import time
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import httpx


@dataclass(frozen=True)
class Endpoint:
    name: str
    path: str                                  # {gid} and {f} (the seat's faction) are filled in
    types: Optional[Tuple[str, ...]] = None    # game types it applies to (None = all)
    new_only: bool = False
    on_load: bool = True                       # read by the SPA when the game is opened


ENDPOINTS: List[Endpoint] = [
    Endpoint("game", "/games/{gid}"),
    Endpoint("log", "/games/{gid}/log"),
    Endpoint("deck_state", "/games/{gid}/deck-state"),
    Endpoint("active_events", "/games/{gid}/active-events"),
    Endpoint("hand", "/games/{gid}/hand?faction={f}&include_committed=true"),
    Endpoint("shown_to_me", "/games/{gid}/shown-to-me?faction={f}"),
    Endpoint("sync_token", "/games/{gid}/sync-token"),
    Endpoint("diplomacy", "/games/{gid}/diplomacy"),
    Endpoint("tm_headlines", "/games/{gid}/tm/headlines", ("tm",)),
    Endpoint("tm_colonies", "/games/{gid}/tm/colonies", ("tm",)),
    Endpoint("pip_edicts", "/games/{gid}/pip/edicts", ("pip",)),
    Endpoint("ie_ng_hand", "/games/{gid}/ie/ng/hand?faction={f}", ("ie",)),
    Endpoint("vq_stored_loot_counts", "/games/{gid}/stored-loot-counts", ("vq",)),
    Endpoint("vq_loot_captains", "/games/{gid}/vq/loot-captains", ("vq",)),
    # one click away
    Endpoint("discard", "/games/{gid}/discard?faction={f}", on_load=False),
    Endpoint("removed", "/games/{gid}/removed", on_load=False),
    Endpoint("hc_discard", "/games/{gid}/hc-discard?faction={f}", on_load=False),
    Endpoint("vq_board_treasures", "/games/{gid}/board-treasures?faction={f}", ("vq",), on_load=False),
    # only in the new code
    Endpoint("shown_cards", "/games/{gid}/shown-cards?faction={f}", new_only=True),
    Endpoint("home_cards", "/games/{gid}/home-cards", new_only=True, on_load=False),
    Endpoint("tm_diplomacy", "/games/{gid}/tm/diplomacy?faction={f}", ("tm",), new_only=True),
    Endpoint("tm_spring", "/games/{gid}/tm/spring?faction={f}", ("tm",), new_only=True),
    Endpoint("tm_espionage", "/games/{gid}/tm/espionage?faction={f}", ("tm",), new_only=True),
    Endpoint("tm_response_config", "/games/{gid}/tm/response-config?faction={f}", ("tm",), new_only=True),
    Endpoint("tm_resources", "/games/{gid}/tm/resources", ("tm",), new_only=True),
    Endpoint("tm_replacements", "/games/{gid}/tm/replacements", ("tm",), new_only=True),
]

USER_ENDPOINTS = [("me", "/me"), ("my_games", "/games")]


def seat_key(seat: dict, dup: bool) -> str:
    return f"{seat['faction']}@{seat['user_id']}" if dup else seat["faction"]


def seats_of(players: List[dict]) -> List[dict]:
    """Every seat to read the game as: each player row with a faction (the
    moderator included). ``key`` names it in the captures."""
    seats = [p for p in players if p.get("faction")]
    count: Dict[str, int] = {}
    for s in seats:
        count[s["faction"]] = count.get(s["faction"], 0) + 1
    return [{**s, "key": seat_key(s, count[s["faction"]] > 1)} for s in seats]


def _get(client: httpx.Client, path: str, token: str) -> dict:
    t0 = time.time()
    try:
        r = client.get("/api/castle" + path, headers={"Authorization": f"Bearer {token}"})
    except httpx.HTTPError as e:
        return {"status": None, "error": f"{type(e).__name__}: {e}", "ms": int((time.time() - t0) * 1000)}
    out = {"status": r.status_code, "ms": int((time.time() - t0) * 1000)}
    try:
        out["body"] = r.json()
    except ValueError:
        out["body"] = r.text[:2000]
    return out


def capture(base_url: str, games: List[dict], tokens: Dict[str, str], side: str,
            progress=None) -> dict:
    """{"games": {gid: {seat_key: {endpoint: response}}}, "users": {uid: {...}}}"""
    out = {"side": side, "games": {}, "users": {}}
    users = set()
    with httpx.Client(base_url=base_url, timeout=120) as client:
        for i, g in enumerate(games):
            gres = {}
            for seat in g["seats"]:
                tok = tokens.get(str(seat["user_id"]))
                if not tok:
                    gres[seat["key"]] = {"_error": "no token (user without e-mail?)"}
                    continue
                users.add(str(seat["user_id"]))
                res = {}
                for ep in ENDPOINTS:
                    if ep.types and g["game_type_code"] not in ep.types:
                        continue
                    if ep.new_only and side == "old":
                        continue
                    res[ep.name] = _get(client, ep.path.format(gid=g["id"], f=seat["faction"]), tok)
                gres[seat["key"]] = res
            out["games"][str(g["id"])] = gres
            if progress:
                progress(i + 1, len(games))
        for uid in sorted(users, key=int):
            out["users"][uid] = {name: _get(client, path, tokens[uid]) for name, path in USER_ENDPOINTS}
    return out
