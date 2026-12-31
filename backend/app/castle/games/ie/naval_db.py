"""IE naval battles on the database (PR 7c-2): the sequence of games/ie/naval.py in
game_variables.ie_naval, one step at a time, each to its player.

Steps: intercept (each enemy player with ships in ports on the box, in turn) →
avoid (each defending player, in turn) → mines (a key port: the server rolls;
with more than two hits the attacker may take two and retreat) → mine_losses →
decl_att → decl_def → (the dice) → recoil → loss_att → loss_def → retreat (the
loser; the attacker's is forced) → done.
"""
from typing import Optional

from ... import deck_engine as de
from ... import ie_tracks as T
from ...hand_sizes import IE_PLAYERS
from . import battle as LB
from . import naval as N


def _save(db, game, gv):
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    db.flush()


def _ms(gv):
    return [m for m in gv.get("ie_markers") or [] if isinstance(m, dict)]


def sides(gv, st):
    """(the attacker's side, the defender's): in a server-run war every power of each side, the
    allies in the war too (they intercept, and their ports count: 19.1, 19.5, 4.9.4); else the
    powers named and their allied minors."""
    from .war_left import lineup
    war = lineup(gv, st["attacker"])
    if war is not None and set(st["against"]) & war[1]:
        return war
    ms = _ms(gv)
    att = LB.friendly_powers(ms, {st["attacker"]})
    dfn = LB.friendly_powers(ms, set(st["against"])) - att
    return att, dfn


def view(game, st: dict) -> dict:
    gv = game.game_variables or {}
    board, ms = T.board(), _ms(gv)
    att, dfn = sides(gv, st)
    au, du = N.units(board, ms, st["space"], att), N.units(board, ms, st["space"], dfn)
    out = dict(st, att_units=[{k: u[k] for k in ("key", "type", "face", "group", "dn")} for u in au],
               def_units=[{k: u[k] for k in ("key", "type", "face", "group", "dn")} for u in du],
               modifiers=N.modifiers(board, ms, st["space"], st.get("came_from"), au, du, att, dfn, bool(st.get("failed_avoid"))))
    for side, lst in (st.get("card_mods") or {}).items():       # Ironclads, Damn the Torpedoes (responses.py)
        out["modifiers"][side] = list(out["modifiers"][side]) + [tuple(x) for x in lst]
    if gv.get("great_war"):                                      # 27.6: exhausted manpower (gw_trench.py)
        from . import gw_trench as TR
        for side, us, lead in (("att", au, st["attacker"]), ("def", du, None)):
            if TR.exhausted(gv, lead or TR.fleet_lead(us)):
                out["modifiers"][side] = list(out["modifiers"][side]) + [(TR.EXHAUSTED, -1)]
    step, who = st["step"], st.get("waiting")
    if step == "intercept" and who:
        out["choices"] = {"ports": N.intercept_ports(board, ms, st["space"], dfn).get(who, [])}
    elif step == "avoid" and who:
        out["choices"] = {"destinations": N.avoid_destinations(board, ms, st["space"], st.get("came_from"), dfn, att),
                          "drm": N.avoid_drm(board, ms, st["space"], st.get("came_from"), dfn, att)}
    elif step in ("mine_losses", "loss_att", "loss_def"):
        side = "att" if step in ("mine_losses", "loss_att") else "def"
        us = au if side == "att" else du
        n = st["mine_hits_taken"] if step == "mine_losses" else st["losses"][side]
        out["choices"] = {"n": n, "units": [{k: u[k] for k in ("key", "type", "face", "dn", "minor")} for u in N.ships(us)],
                          "suggest": N.auto_plan(us, n)}
    elif step == "retreat":
        out["choices"] = {"destinations": _retreat_options(gv, st)}
    return out


def _who(gv, st) -> Optional[str]:
    """The player the current step waits for (None: the server)."""
    step = st["step"]
    ms = _ms(gv)
    if step in ("intercept", "avoid"):
        return st.get("waiting")
    if step in ("mines_choice", "mine_losses", "decl_att", "loss_att"):
        return st["attacker"]
    if step == "retreat" and st["result"]["victor"] == "def":
        return st["attacker"]
    if step in ("decl_def", "loss_def", "retreat"):
        return N.owner(ms, st["main_defender"])
    if step == "recoil":
        return st["attacker"] if st["result"]["victor"] == "att" else N.owner(ms, st["main_defender"])
    return None


def start(db, game, player, space: str, against: list, came_from: Optional[str], user_id, user_name,
          no_avoid: bool = False, opening: bool = False) -> dict:
    """opening: two fleets already in the box as a war's maneuver begins (15.1; war_extra.py). no_avoid: ships displaced from their port attack and the defenders cannot avoid battle
    (19.11; IE-5b, games/ie/war_moves.py)."""
    if game.game_type_code != "ie":
        raise ValueError("Naval battles are only available in Imperial Elegy")
    gv = dict(game.game_variables or {})
    if not (gv.get("ie_board") and isinstance(gv.get("ie_markers"), list)):
        raise ValueError("Naval battles need the map in use")
    if gv.get("ie_naval") or gv.get("ie_battle"):
        raise ValueError("A battle is already being resolved")
    board, ms = T.board(), _ms(gv)
    is_box = N.is_box(board, space)
    if not is_box and not (board["by_id"].get(space) or {}).get("ports"):
        raise ValueError("A naval battle is in a naval box or a port")
    me = player.faction
    att = LB.friendly_powers(ms, {me})
    if not N.units(board, ms, space, att) or (not is_box and not N.ships(N.units(board, ms, space, att))):
        raise ValueError("You have no naval units there")
    against = [p for p in (against or []) if isinstance(p, str) and p]
    if not against:
        here = {(board["pieces"].get(m.get("type")) or {}).get("power") for m in ms if m.get("space") == space} - att - {None}
        against = sorted({N.owner(ms, u["power"]) or u["power"] for u in N.ships(N.units(board, ms, space, here))})
    if not against:
        raise ValueError("Say against whom: there are no enemy ships there")
    att, dfn = sides(gv, {"attacker": me, "against": against})
    if came_from and came_from != space and not N.is_box(board, came_from) and came_from not in board["by_id"]:
        raise ValueError("Where did the attackers come from?")
    st = {"space": space, "attacker": me, "against": against, "came_from": came_from, "turn": de._current_turn(db, game.id),
          "step": "intercept", "queue": [], "waiting": None, "intercepted": False, "failed_avoid": False, "decl": {}}
    if no_avoid:
        st["no_avoid"] = True
    if opening:
        st["opening"] = True
    if gv.get("great_war"):
        st["dn"] = N.dreadnoughts(board, ms)              # 30.0: the dreadnoughts lost in it
    du = N.ships(N.units(board, ms, space, dfn))
    st["main_defender"] = du[0]["power"] if du else against[0]
    if is_box:
        st["queue"] = sorted(N.intercept_ports(board, ms, space, dfn), key=lambda p: IE_PLAYERS.index(p))
    de._log(db, game.id, st["turn"], user_id, user_name, "ie_naval_start",
            {"space": space, "attacker": me, "against": against, "came_from": came_from})
    return _next(db, game, gv, st, user_id, user_name)


def _next(db, game, gv, st, user_id, user_name) -> dict:
    """Move on to the next step that needs a player (or finish)."""
    board = T.board()
    for _ in range(20):
        ms = _ms(gv)
        att, dfn = sides(gv, st)
        step = st["step"]
        if step == "intercept":
            if st["queue"]:
                st["waiting"] = st["queue"].pop(0)
                if _served(game, st["waiting"]):
                    st["waiting"] = None
                    continue
                return _park(db, game, gv, st)
            st["step"], st["waiting"] = "avoid", None
            alone = N.units(board, ms, st["space"], att)
            if alone and not N.ships(alone):             # a land unit with no escort (12.3): 19.61 (2)
                if st["intercepted"]:
                    gv["ie_markers"] = N.move_all(ms, alone, None)
                    return _finish(db, game, gv, st, user_id, user_name, "a land unit caught alone at sea is eliminated (19.61)")
                return _finish(db, game, gv, st, user_id, user_name, "no battle: nobody intercepted the land unit")
            st["queue"] = [] if st["intercepted"] or st.get("no_avoid") else sorted(
                {N.owner(ms, u["power"]) for u in N.ships(N.units(board, ms, st["space"], dfn))} - {None},
                key=lambda p: IE_PLAYERS.index(p))
            continue
        if step == "avoid":
            if st["queue"]:
                st["waiting"] = st["queue"].pop(0)
                if not _served(game, st["waiting"]) and N.avoid_destinations(board, ms, st["space"], st.get("came_from"), dfn, att):
                    return _park(db, game, gv, st)
                continue
            st["waiting"] = None
            du = N.ships(N.units(board, ms, st["space"], dfn))
            if not du:
                return _finish(db, game, gv, st, user_id, user_name, "no battle: no enemy ships left there")
            st["main_defender"] = du[0]["power"]
            st["step"] = "cards"
            continue
        if step == "cards":                        # "at the start of a naval battle" (responses.py), then the mines
            from . import responses as R
            if R.on(game) and not st.get("cards_asked"):
                st["cards_asked"] = True
                gv["ie_naval"] = st
                _save(db, game, gv)
                ap = {N.owner(ms, u["power"]) for u in N.ships(N.units(board, ms, st["space"], att))} - {None}
                dp = {N.owner(ms, u["power"]) for u in N.ships(N.units(board, ms, st["space"], dfn))} - {None}
                if R.offer(db, game, "naval", {"space": st["space"], "sides": sorted(ap | dp), "att": sorted(ap)}, user_id,
                           user_name, then={"do": "naval"}):
                    return {"naval": view(game, st)}
                gv = dict(game.game_variables or {})
            key_port = not N.is_box(board, st["space"]) and (board["by_id"].get(st["space"]) or {}).get("type") in (
                "key", "capital", "subcapital")
            if key_port and not st.get("no_mines"):
                rng = de.rng_for(db, game)
                dice = N.mines(st["turn"], lambda: rng.die(why=f"IE 19.4 mines in {st['space']}"))
                hits = sum(1 for d in dice if d >= 4)
                de._log(db, game.id, st["turn"], user_id, user_name, "ie_naval_mines", {"space": st["space"], "dice": dice, "hits": hits})
                st["mine_hits"] = hits
                st["mine_hits_taken"] = hits
                st["step"] = "mines_choice" if hits > 2 else ("mine_losses" if hits else "decl_att")
            else:
                st["step"] = "decl_att"
            continue
        if step in ("mines_choice", "mine_losses", "decl_att", "decl_def", "recoil", "loss_att", "loss_def", "retreat"):
            if step in ("loss_att", "loss_def") and not st["losses"][step[-3:]]:
                st["step"] = "loss_def" if step == "loss_att" else "retreat"
                continue
            if step == "retreat":
                if not _retreat_needed(gv, st):
                    if st["result"]["victor"] == "att" and not N.is_box(board, st["space"]):
                        _do_retreat(db, game, gv, st, None, user_id, user_name)    # 19.9 all the same: fort, victors back
                    return _finish(db, game, gv, st, user_id, user_name, None)
                opts = _retreat_options(gv, st)
                if (st["result"]["victor"] == "def" and not st.get("opening")) or len(opts) <= 1:
                    # the attacker retreats where it came from, a defender with one place or none: no choice
                    _do_retreat(db, game, gv, st, None, user_id, user_name)
                    return _finish(db, game, gv, st, user_id, user_name, None)
            who = _who(gv, st)
            if who is None or _served(game, who):
                _answer(db, game, gv, st, {}, user_id, user_name)
                continue
            st["waiting"] = who
            return _park(db, game, gv, st)
        if step == "done":
            return _finish(db, game, gv, st, user_id, user_name, None)
        raise ValueError(f"naval battle: unknown step {step}")
    raise ValueError("naval battle: too many steps")


def _served(game, who: Optional[str]) -> bool:
    """A power nobody plays, in a server-run war: the server plays its part (war_extra.py)."""
    from . import war_extra as EX
    return EX.server_plays(game, who)


def _retreat_options(gv, st) -> list:
    """Where the loser goes: the defender's choice; the attacker back where it came from, or in a war's
    opening battle (15.1), where nobody came from anywhere, as a defender does (READING)."""
    board, ms = T.board(), _ms(gv)
    att, dfn = sides(gv, st)
    if st["result"]["victor"] == "def":
        return N.retreat_destinations(board, ms, st["space"], st.get("came_from"), att, dfn, not st.get("opening"))
    return N.retreat_destinations(board, ms, st["space"], st.get("came_from"), dfn, att, False)


def cards_answered(db, game, user_id, user_name) -> dict:
    """The cards at the start of the battle are answered: the mines, the declarations."""
    gv = dict(game.game_variables or {})
    st = dict(gv.get("ie_naval") or {})
    return _next(db, game, gv, st, user_id, user_name) if st.get("step") == "cards" else {}


def _park(db, game, gv, st) -> dict:
    gv["ie_naval"] = st
    _save(db, game, gv)
    return {"naval": view(game, st)}


def _retreat_needed(gv, st) -> bool:
    board, ms = T.board(), _ms(gv)
    att, dfn = sides(gv, st)
    loser = dfn if st["result"]["victor"] == "att" else att
    return bool(N.units(board, ms, st["space"], loser))


def _do_retreat(db, game, gv, st, dest, user_id, user_name):
    board, ms = T.board(), _ms(gv)
    att, dfn = sides(gv, st)
    att_lost = st["result"]["victor"] == "def"
    side, enemy = (att, dfn) if att_lost else (dfn, att)
    us = N.units(board, ms, st["space"], side)
    opts = _retreat_options(gv, st)
    if dest is not None and dest not in opts:
        raise ValueError(f"Retreat to one of: {', '.join(opts) or 'nowhere (eliminated)'}")
    to = dest if dest is not None else (opts[0] if opts else None)
    ms = N.move_all(ms, us, to)
    rep = {"side": "att" if att_lost else "def", "to": to, "units": len(us)}
    if not att_lost and not N.is_box(board, st["space"]):
        # 19.9: the defender loses in its port: its fort falls; the victors go back to their box
        fort = [i for i, m in enumerate(ms) if m.get("space") == st["space"] and m.get("type") == "fort"]
        ms = [m for i, m in enumerate(ms) if i not in fort]
        rep["fort"] = bool(fort)
        if st.get("came_from") and N.is_box(board, st["came_from"]):
            back = N.ships(N.units(board, ms, st["space"], att))
            ms = N.move_all(ms, back, st["came_from"])
            rep["victors_back"] = st["came_from"]
    gv["ie_markers"] = ms
    de._log(db, game.id, st["turn"], user_id, user_name, "ie_naval_retreat", dict(rep, space=st["space"]))


def _roll(db, game, gv, st, user_id, user_name):
    board, ms = T.board(), _ms(gv)
    att, dfn = sides(gv, st)
    v = view(game, st)
    total = {s: sum(x for _, x in v["modifiers"][s]) + int((st["decl"].get(s) or {}).get("extra") or 0) for s in ("att", "def")}
    rng = de.rng_for(db, game)
    ad = rng.die(why=f"IE 19.5 naval battle in {st['space']}: attacker")
    dd = rng.die(why=f"IE 19.5 naval battle in {st['space']}: defender")
    r = LB.roll(ad, dd, total["att"], total["def"], False, False, False)
    res = LB.with_recoil(LB.crt(r["diff"]), bool(gv.get("ie_hydraulic_recoil")))
    if res["decisive"]:                                   # † naval: the loser doubles its losses
        loser = "def" if res["victor"] == "att" else "att"
        res[loser] *= 2
    st["result"], st["losses"] = res, {"att": res["att"], "def": res["def"]}
    if gv.get("great_war"):                               # 30.0: a decisive defeat of two naval units or more
        st["strength"] = {"att": len(N.ships(N.units(board, ms, st["space"], att))),
                          "def": len(N.ships(N.units(board, ms, st["space"], dfn)))}
    out = dict(r, result=res, totals=total, modifiers=v["modifiers"], decl=st["decl"], space=st["space"],
               attacker=st["attacker"], defender=st["main_defender"])
    gv["ie_last_naval"] = out
    de._log(db, game.id, st["turn"], user_id, user_name, "ie_naval_battle", out)
    st["step"] = "recoil" if res.get("victor_may_add") else "loss_att"


def _answer(db, game, gv, st, a: dict, user_id, user_name):
    """Resolve the current step with this answer ({}: the server's own choice)."""
    board, ms = T.board(), _ms(gv)
    att, dfn = sides(gv, st)
    step, turn = st["step"], st["turn"]
    if step == "intercept":
        ports = [p for p in (a.get("ports") or []) if p in N.intercept_ports(board, ms, st["space"], dfn).get(st["waiting"], [])]
        rng = de.rng_for(db, game)
        for p in ports:
            us = [u for u in N.ships(N.units(board, ms, p, dfn)) if N.owner(ms, u["power"]) == st["waiting"]]
            drm = N.intercept_drm(board, ms, st["space"], p, dfn, att, any(u["power"] == "uk" for u in us))
            d = rng.die(why=f"IE 19.1 interception from {p}")
            ok = d + sum(x for _, x in drm) >= 5
            if ok:
                ms = N.move_all(ms, us, st["space"])
                gv["ie_markers"] = ms
                st["intercepted"] = True
            de._log(db, game.id, turn, user_id, user_name, "ie_naval_intercept",
                    {"player": st["waiting"], "port": p, "die": d, "drm": drm, "success": ok, "units": len(us)})
        if not ports:
            de._log(db, game.id, turn, user_id, user_name, "ie_naval_intercept", {"player": st["waiting"], "declined": True})
        st["waiting"] = None
        return
    if step == "avoid":
        to = a.get("to")
        if to:
            opts = N.avoid_destinations(board, ms, st["space"], st.get("came_from"), dfn, att)
            if to not in opts:
                raise ValueError(f"Avoid to one of: {', '.join(opts)}")
            drm = N.avoid_drm(board, ms, st["space"], st.get("came_from"), dfn, att)
            d = de.rng_for(db, game).die(why=f"IE 19.2 avoid battle from {st['space']}")
            ok = d + sum(x for _, x in drm) >= 5
            mine = [u for u in N.units(board, ms, st["space"], dfn) if N.owner(ms, u["power"]) == st["waiting"]]
            if ok:
                gv["ie_markers"] = N.move_all(ms, mine, to)
                st["avoided"] = True
            else:
                st["failed_avoid"] = True
            de._log(db, game.id, turn, user_id, user_name, "ie_naval_avoid",
                    {"player": st["waiting"], "to": to, "die": d, "drm": drm, "success": ok})
        else:
            de._log(db, game.id, turn, user_id, user_name, "ie_naval_avoid", {"player": st["waiting"], "declined": True})
        st["waiting"] = None
        return
    if step == "mines_choice":
        if a.get("retreat"):
            st["mine_hits_taken"], st["mine_retreat"] = 2, True
        st["step"] = "mine_losses"
        return
    if step in ("mine_losses", "loss_att", "loss_def"):
        side = "def" if step == "loss_def" else "att"
        us = N.units(board, ms, st["space"], att if side == "att" else dfn)
        n = st["mine_hits_taken"] if step == "mine_losses" else st["losses"][side]
        plan = {k: int(v) for k, v in (a.get("plan") or N.auto_plan(us, n)).items() if int(v or 0) > 0}
        try:
            ms, rep = N.apply_losses(ms, us, plan, n)
        except ValueError:
            if a.get("plan"):
                raise
            ms, rep = N.apply_losses(ms, us, plan, n, forced=True)   # the server's plan: never refused (P3)
        gv["ie_markers"] = ms
        de._log(db, game.id, turn, user_id, user_name, "ie_naval_losses", dict(rep, side=side, n=n, mines=step == "mine_losses",
                                                                             auto=not a.get("plan")))
        if step == "mine_losses":
            if st.get("mine_retreat"):
                st["result"] = {"victor": "def", "decisive": False}
                _do_retreat(db, game, gv, st, None, user_id, user_name)
                st["step"] = "done"
            else:
                st["step"] = "decl_att" if N.ships(N.units(board, ms, st["space"], att)) else "done"
        elif step == "loss_att":
            st["step"] = "loss_def"
        else:
            st["step"] = "retreat"
        return
    if step in ("decl_att", "decl_def"):
        side = step[-3:]
        extra = int(a.get("extra") or 0)
        if abs(extra) > 6:
            raise ValueError("Other modifiers: between -6 and +6")
        st["decl"] = dict(st["decl"], **{side: {"extra": extra, "notes": str(a.get("notes") or "")[:200]}})
        de._log(db, game.id, turn, user_id, user_name, "ie_naval_declared", dict(st["decl"][side], side=side))
        if side == "att":
            st["step"] = "decl_def"
        else:
            _roll(db, game, gv, st, user_id, user_name)
        return
    if step == "recoil":
        if a.get("add"):
            st["losses"] = {"att": st["losses"]["att"] + 1, "def": st["losses"]["def"] + 1}
        de._log(db, game.id, turn, user_id, user_name, "ie_battle_recoil", {"add": bool(a.get("add")), "naval": True})
        st["step"] = "loss_att"
        return
    if step == "retreat":
        _do_retreat(db, game, gv, st, a.get("to"), user_id, user_name)
        st["step"] = "done"
        return
    raise ValueError("Nothing to answer in this naval battle")


def answer(db, game, player, a: dict, user_id, user_name, is_admin=False) -> dict:
    gv = dict(game.game_variables or {})
    st = dict(gv.get("ie_naval") or {})
    if not st:
        raise ValueError("No naval battle is being resolved")
    who = st.get("waiting") or _who(gv, st)
    if not is_admin and (not player or player.faction != who):
        raise ValueError(f"It is {who or 'the server'}'s to answer")
    _answer(db, game, gv, st, a or {}, user_id, user_name)
    return _next(db, game, gv, st, user_id, user_name)


def cancel(db, game, player, user_id, user_name, is_admin=False) -> None:
    gv = dict(game.game_variables or {})
    st = gv.get("ie_naval")
    if not st:
        raise ValueError("No naval battle is being resolved")
    if not is_admin and (not player or player.faction != st["attacker"]):
        raise ValueError("Only the attacker can call it off")
    if st["step"] not in ("intercept", "avoid", "decl_att", "decl_def"):
        raise ValueError("Too late to call it off")
    gv.pop("ie_naval", None)
    _save(db, game, gv)
    de._log(db, game.id, st["turn"], user_id, user_name, "ie_naval_cancelled", {"space": st["space"]})
    from . import war_extra as EX
    EX.resume(db, game, user_id, user_name)


def _finish(db, game, gv, st, user_id, user_name, why) -> dict:
    gv.pop("ie_naval", None)
    _save(db, game, gv)
    de._log(db, game.id, st["turn"], user_id, user_name, "ie_naval_done",
            {"space": st["space"], "why": why, "victor": (st.get("result") or {}).get("victor"),
             "decisive": bool((st.get("result") or {}).get("decisive"))})
    for p in st.get("card_draws") or []:           # "Draw an additional card at the end of the battle"
        from . import responses as R
        R.draw(db, game, p, user_id, user_name)
    from . import war_moves as WM                  # the naval move that brought it on (19.2, 19.8); the GW's 30.0
    WM.after_naval(db, game, st, why, user_id, user_name)
    return {"done": gv.get("ie_last_naval"), "why": why}
