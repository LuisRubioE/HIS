"""Tanto Monta: each player's VP, worked out by the server from the map.

Until November 2026 every browser worked the VP out (tm-map.js, computeVP) and
saved them; two tabs on different versions of the code overwrote each other
for days (France 17 <-> 18). Now the server works them out, the same way, and
the browser only shows them: every write to a TM game ends with ``refresh``,
and VP sent by a browser are ignored.

The sum, as computeVP has it (rules 22.3):
  * each key and strategic space in play, not in unrest or plague, held by a
    player's power: 1 VP, 2 for a key that is a home key of France, North
    Africa or Portugal held by that same power;
  * the VP markers on the player's card (game_variables.tm_vp.store), the old
    Roussillon markers left out;
  * Muslim: the corsair track (0..12);
  * Spain: -1 per Nasrid Resistance the server has recorded;
  * Roussillon: 1 to whoever (Spain or France) holds both Perpignan and Ceret, neither in unrest.
Berber spaces enter play on turn 4; Algiers only counts after the Algiers Regency (20.2),
and Gaeta, Cerignola and Garigliano only after the Death of Ferrante (21.7).
The conditional VP of 22.3 (Granada, Anfa, Rome, Ragusa, Milan, Metz, the Canaries...)
are worked out here too (conditional), with the once-only facts kept in tm_vp_once.
"""
from typing import Dict, Optional

PLAYERS = ("muslim", "portugal", "spain", "france")
SPANISH = {"castile", "aragon", "spain"}
ROUSSILLON_VP = {"vp_roussillon_f", "vp_roussillon_s"}
# 22.3 VP that follow the map (or a fact the server records): worked out here, so
# the same markers on a power card are left out of its sum (a moderator who
# placed one by hand before December 2026 counted it already).
CONDITIONAL_VP = {"vp_granada", "vp_anfa_m", "vp_anfa_p", "vp_tunis", "vp_oran_m", "vp_oran_s", "vp_bejaia_m",
                  "vp_bejaia_s", "vp_naples_s", "vp_naples_f", "vp_milan_f", "vp_metz_f", "vp_ragusa_s", "vp_ragusa_f",
                  "vp_ragusa_p", "vp_ragusa_m", "vp_canaries", "vp_gran_canaria", "vp_tenerife", "vp_allah",
                  "vp_atlantic_3"}
ATLANTIC = ("tangier", "asilah", "sale", "anfa", "mazagan", "safi", "agadir")    # "from Tangier to Agadir" (22.3)
CANARY = {"Gran Canaria": ("galdar", "telde", "real_de_las_palmas"),
          "Tenerife": ("anaza", "acentejo", "la_laguna", "taoro"),
          "El Hierro": ("el_hierro",), "Fuerteventura": ("fuerteventura",), "La Gomera": ("la_gomera",),
          "Lanzarote": ("lanzarote",), "La Palma": ("benahoare",)}
DOUBLE_HOME = {"france", "north_africa", "portugal"}
VP_START_STORE = {"muslim": [{"type": "vp_granada", "vp": 1}, {"type": "vp_anfa_m", "vp": 1}],
                  "portugal": [], "spain": [], "france": []}


class _Map:
    def __init__(self, gv: dict, turn: int):
        from .deck_engine import _tm_board_def
        d = _tm_board_def()
        self.spaces, self.powers, self.turn, self.gv = d["spaces"], d["powers"], turn, gv
        ms = gv.get("tm_markers")
        ms = ms if isinstance(ms, list) else d["initial"]
        self.markers = [m for m in ms if isinstance(m, dict)]
        self._unrest: Dict[Optional[str], set] = {}
        self.ctrl = {}
        for m in self.markers:                     # the first marker on a space counts, as in the browser
            if m.get("kind") == "control" and m.get("space") not in self.ctrl:
                self.ctrl[m.get("space")] = m.get("power")

    def controller(self, sid):
        sp = self.spaces.get(sid)
        if sid == "algiers" and not self.gv.get("algiers_regency"):
            return "independent"                       # 20.2
        from .deck_engine import _tm_home_now
        p = self.ctrl.get(sid) or _tm_home_now(sp, self.gv) or None
        if p and sp and p in SPANISH:
            hs = (sp.get("home"), sp.get("home2"))
            return "castile" if "castile" in hs else "aragon" if "aragon" in hs else "spain"
        return p

    def player_of(self, power):
        if not power:
            return None
        if power in SPANISH:
            return "spain"
        return (self.powers.get(power) or {}).get("player") or None

    def in_play(self, sp):
        return not (sp.get("berber") and self.turn < 4)

    def holder(self, sid):
        """The player who may count sid toward an objective: "A space in unrest may not be counted by
        a player toward any objective that requires control of one or more spaces" (12.4). Plague
        says nothing of the kind."""
        from .games.tm.engagement import unrest_spaces
        c = self.controller(sid)
        if c not in self._unrest:
            self._unrest[c] = unrest_spaces(dict(self.gv, tm_markers=self.markers), [c])
        return None if sid in self._unrest[c] else self.player_of(c)


def _num(x) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def conditional(gv: dict, mp: "_Map") -> Dict[str, list]:
    """22.3, the VP that hold while their condition does: [{type, label, vp}] a player.
    A space in unrest does not count for them (12.4, _Map.holder); one with Plague does."""
    out = {p: [] for p in PLAYERS}
    held = mp.holder
    add = lambda p, t, label, vp: out[p].append({"type": t, "label": label, "vp": vp})
    once = gv.get("tm_vp_once") if isinstance(gv.get("tm_vp_once"), dict) else {}
    rulers = gv.get("rulers") if isinstance(gv.get("rulers"), dict) else {}
    # Muslim
    if held("granada") == "muslim":
        add("muslim", "vp_granada", "Granada", 1)
    if held("anfa") == "muslim":
        add("muslim", "vp_anfa_m", "Anfa", 1)
    if held("anfa") == "portugal":
        add("portugal", "vp_anfa_p", "Anfa", 2)
    if gv.get("algiers_regency") and held("tunis") == "muslim":
        add("muslim", "vp_tunis", "Tunis (after the Algiers Regency)", 1)
    if gv.get("cisneros_regent"):
        for sid, nm in (("oran", "Oran"), ("bejaia", "Béjaïa")):
            if held(sid) == "muslim":
                add("muslim", f"vp_{sid}_m", f"{nm} (after Cardinal Cisneros Regent)", 1)
    if once.get("allah"):
        add("muslim", "vp_allah", f"Allah is Great: Rome taken (Turn {once['allah']})", 5)
    # Spain: Cisneros the ruler
    if rulers.get("spain") == "cardinal_cisneros":
        for sid, nm in (("oran", "Oran"), ("bejaia", "Béjaïa")):
            if held(sid) == "spain":
                add("spain", f"vp_{sid}_s", f"{nm} (Cisneros ruler)", 1)
        if held("badis") == "spain" and held("melilla") == "spain":
            add("spain", "vp_badis_melilla", "Badis and Melilla (Cisneros ruler)", 1)
    # Dynastic rights over Naples, after the Death of Ferrante: Naples and two strategic spaces of the old kingdom
    if gv.get("naples_dissolved"):
        strat = [sid for sid, sp in mp.spaces.items() if sp.get("home") == "naples" and sp.get("type") == "strategic"]
        for p, t in (("spain", "vp_naples_s"), ("france", "vp_naples_f")):
            if held("naples") == p and sum(1 for x in strat if held(x) == p) >= 2:
                add(p, t, "Dynastic rights over Naples", 1)
    # France: Metz, Milan; the three International Treaties
    if held("metz") == "france":
        add("france", "vp_metz_f", "Metz", 1)
    if held("milan") == "france":
        add("france", "vp_milan_f", "Milan", 1)
    ff = (((gv.get("tm_vp") or {}).get("flags") or {}).get("france") or {}) if isinstance(gv.get("tm_vp"), dict) else {}
    if ff.get("etaples") and ff.get("senlis") and gv.get("treaty_barcelona") and held("milan") == "france" \
            and "france" in (held("nice"), held("modena")) and "france" in (held("florence"), held("venice"), held("genoa")):
        # 21.7 France Turns Towards Italy: the three treaties, Milan, Nice or Modena, and Florence, Venice or Genoa
        add("france", "vp_treaties", "Turning to Italy: the three treaties, Milan, Nice or Modena, Florence, Venice or Genoa", 2)
    # Ragusa: a major power that holds it
    r = held("ragusa")
    if r in PLAYERS:
        add(r, "vp_ragusa_" + {"spain": "s", "france": "f", "portugal": "p", "muslim": "m"}[r], "Ragusa", 1)
    # 12.6 the Canary Islands: Gran Canaria and Tenerife 1 VP each, all seven 1 VP
    owners = {}
    for isl, sps in CANARY.items():
        ps = {held(x) for x in sps}
        owners[isl] = ps.pop() if len(ps) == 1 else None
    for isl, t in (("Gran Canaria", "vp_gran_canaria"), ("Tenerife", "vp_tenerife")):
        if owners[isl] in PLAYERS:
            add(owners[isl], t, isl, 1)
    alls = set(owners.values())
    if len(alls) == 1 and next(iter(alls)) in PLAYERS:
        add(next(iter(alls)), "vp_canaries", "All seven Canary Islands", 1)
    # Portugal: Atlantic Coast Supremacy, 3 VP from the first time until a peace with North Africa
    atl = once.get("atlantic") if isinstance(once.get("atlantic"), dict) else None
    if atl and not atl.get("lost"):
        add("portugal", "vp_atlantic_3", f"Atlantic Coast Supremacy (Turn {atl.get('turn')})", 3)
    return out


def compute(gv: dict, turn: int) -> Dict[str, dict]:
    """Each player's VP and where they come from."""
    gv = gv or {}
    from .deck_engine import tm_space_type
    mp = _Map(gv, turn)
    out = {p: {"base": 0, "items": 0, "corsairs": 0, "nasrid": 0, "roussillon": 0, "cond": 0, "cond_list": [],
               "spaces": []} for p in PLAYERS}
    blocked = {m.get("space") for m in mp.markers
               if m.get("kind") == "status" and m.get("type") in ("unrest", "plague")}
    from .games.tm.engagement import uprising_spaces
    uprising = uprising_spaces(dict(gv, tm_markers=mp.markers))
    for sid, sp in mp.spaces.items():
        typ = tm_space_type(gv, sid)            # 21.7: Naples' strategic spaces are simple until Ferrante's death
        if typ not in ("key", "strategic") or not mp.in_play(sp) or sid in blocked:
            continue
        home = sp.get("home")
        if sid == "algiers" and gv.get("algiers_regency"):
            home = "north_africa"   # 20.2: a Berber home space after the Algiers Regency (independent before)
        who = mp.controller(sid)
        pl = mp.player_of(who)
        if pl not in out or (sid in uprising and who not in ("nasrid", "morisco")):
            continue                # 20.1: a Morisco Uprising is Unrest for all but the Nasrids (VICTORY-1, 25 Dec 2026)
        two = typ == "key" and who in DOUBLE_HOME and who in (home, sp.get("home2"))
        out[pl]["base"] += 2 if two else 1
        out[pl]["spaces"].append(sid)
    # Ottomans Seize Otranto (TM-023): 2 VP to the Muslim while he holds Otranto (not in unrest, 12.4;
    # Plague cancels only the VP of the space itself, 22.3)
    if gv.get("otranto_seized") and mp.holder("otranto") == "muslim":
        out["muslim"]["base"] += 2
        out["muslim"]["spaces"].append("otranto")
    # 20.4 Resistance of the Beltranejos: Tui is a key worth 1 VP to Portugal while the Beltranejos hold it
    if gv.get("tui_key") and mp.controller("tui") == "beltranejos" and "tui" not in blocked:
        out["portugal"]["base"] += 1
        out["portugal"]["spaces"].append("tui")
    raw = gv.get("tm_vp")
    tv = raw if isinstance(raw, dict) else {"store": VP_START_STORE, "corsairs": 0}
    store = tv.get("store") if isinstance(tv.get("store"), dict) else {}
    corsairs = int(max(0, min(12, _num(tv.get("corsairs")))))
    nres = len(gv.get("tm_nasrid_resistance") or [])
    a, b = mp.holder("perpignan"), mp.holder("ceret")
    rous = a if a and a == b and a in ("spain", "france") else None
    cond = conditional(gv, mp)
    for p in PLAYERS:
        items = [x for x in (store.get(p) or []) if isinstance(x, dict) and x.get("type") not in ROUSSILLON_VP
                 and x.get("type") not in CONDITIONAL_VP]
        o = out[p]
        o["items"] = sum(_num(x.get("vp")) for x in items)
        o["corsairs"] = corsairs if p == "muslim" else 0
        o["nasrid"] = -nres if p == "spain" else 0
        o["roussillon"] = 1 if p == rous else 0
        o["cond_list"] = cond[p]
        o["cond"] = sum(x["vp"] for x in cond[p])
        total = o["base"] + o["items"] + o["corsairs"] + o["nasrid"] + o["roussillon"] + o["cond"]
        o["total"] = int(total) if float(total).is_integer() else total
    return out


def totals(gv: dict, turn: int) -> Dict[str, int]:
    return {p: v["total"] for p, v in compute(gv, turn).items()}


def refresh(db, game, user_id: Optional[int] = None, user_name: str = "system",
            turn: Optional[int] = None) -> Dict[str, int]:
    """Set each TM player's current_vp to what the map gives, and journal the
    changes. Returns the changes {faction: new VP}."""
    if getattr(game, "game_type_code", None) != "tm" or getattr(game, "status", None) not in ("active", None):
        return {}
    from . import models as m
    from .deck_engine import _log
    t = turn if turn is not None else (game.current_turn or 1)
    gv0 = game.game_variables or {}
    if gv0.get("tui_key") and _Map(gv0, t).controller("tui") != "beltranejos":
        # 20.4: once another power holds Tui, the square marker goes and it is a simple space again
        from .deck_engine import _tm_save_gv
        _tm_save_gv(db, game, dict(gv0, tui_key=False))
        _log(db, game.id, t, user_id, user_name, "tm_tui_key_lost", {})
    _record(db, game, t, user_id, user_name)
    want = totals(game.game_variables or {}, t)
    players = db.query(m.CastleGamePlayer).filter(m.CastleGamePlayer.game_id == game.id,
                                                   m.CastleGamePlayer.faction.in_(PLAYERS)).all()
    new, old = {}, {}
    for p in players:
        v = want.get(p.faction)
        if v is not None and p.current_vp != v:
            old[p.faction], new[p.faction] = p.current_vp, v
            p.current_vp = v
    if new:
        db.flush()
        _log(db, game.id, game.current_turn or 1, user_id, user_name, "tm_vp_from_map", {"vp": new, "old_vp": old})
    return new


def _card_played(db, game, nid: str) -> bool:
    from . import models as m
    return db.query(m.CastleGameCardInstance).join(m.CastleCard, m.CastleCard.id == m.CastleGameCardInstance.card_id) \
        .filter(m.CastleGameCardInstance.game_id == game.id, m.CastleCard.card_natural_id == nid,
                m.CastleGameCardInstance.played_at.isnot(None)).first() is not None


def _record(db, game, t: int, user_id, user_name) -> None:
    """The facts the conditional VP hang on that the map alone does not keep:
      * Algiers Regency (TM-033) and Cardinal Cisneros Regent (TM-037) played, read
        once from the cards for games that began before the events set them;
      * the first time the Muslim holds Rome (21.7 Enemy of Islam: a 5 VP marker);
      * Portugal's Atlantic Coast Supremacy: the first time it holds every port from
        Tangier to Agadir, lost when Portugal and North Africa make peace afterwards
        (a war between them seen after it, then no war);
    and, for the page, the conditional VP of each player (tm_vp_cond)."""
    from .deck_engine import _log
    gv0 = game.game_variables or {}
    gv = dict(gv0)
    once = dict(gv.get("tm_vp_once") or {}) if isinstance(gv.get("tm_vp_once"), dict) else {}
    logs = []
    for flag, nid in (("algiers_regency", "TM-033"), ("cisneros_regent", "TM-037")):
        if not gv.get(flag) and _card_played(db, game, nid):      # however it was played (impulse, Headline, Winter)
            gv[flag] = True
    if not gv.get("tm_vp_synced"):
        gv["tm_vp_synced"] = True
        store = ((gv.get("tm_vp") or {}).get("store") or {}) if isinstance(gv.get("tm_vp"), dict) else {}
        if any(isinstance(x, dict) and x.get("type") == "vp_allah" for x in store.get("muslim") or []):
            once.setdefault("allah", t)
        if any(isinstance(x, dict) and x.get("type") == "vp_atlantic_3" for x in store.get("portugal") or []):
            once.setdefault("atlantic", {"turn": t, "war_seen": False, "lost": False})
    mp = _Map(gv, t)
    held = lambda sid: mp.player_of(mp.controller(sid))
    if not once.get("allah") and held("rome") == "muslim":
        once["allah"] = t
        logs.append(("tm_vp_allah", {"turn": t, "vp": 5}))
    atl = dict(once["atlantic"]) if isinstance(once.get("atlantic"), dict) else None
    from .games.tm import diplomacy as DIP
    at_war = DIP.relation(gv, "portugal", "north_africa") == "war"
    if atl is None and all(mp.holder(s) == "portugal" for s in ATLANTIC):
        atl = {"turn": t, "war_seen": at_war, "lost": False}
        logs.append(("tm_vp_atlantic", {"turn": t, "vp": 3}))
    elif atl and not atl.get("lost"):
        if at_war:
            atl["war_seen"] = True
        elif atl.get("war_seen"):
            atl["lost"] = True
            logs.append(("tm_vp_atlantic_lost", {"turn": t, "vp": -3}))
    if atl is not None:
        once["atlantic"] = atl
    gv["tm_vp_once"] = once
    gv["tm_vp_cond"] = conditional(gv, mp)
    if gv != gv0:
        game.game_variables = gv
        from sqlalchemy.orm.attributes import flag_modified
        flag_modified(game, "game_variables")
        db.flush()
    for kind, data in logs:
        _log(db, game.id, t, user_id, user_name, kind, data)
