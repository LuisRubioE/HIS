"""TM audit: whole games played through the players' own routes, to find what a
player can no longer do now that the map is closed to hand edits (step 3) and
the rules are enforced (G3).

    cd backend && python -m tests.tm_audit --games 3 --turns 3 --out /tmp/tm_audit.md

Each game is a fresh SQLite database with the real card list
(tests/data_tm_catalog.json), four players and a moderator. The players play
the Diplomacy, the Headlines, the Spring, every impulse of the Action Phase
(cards for CP or event, the action menu, land moves, the windows and battles
they are asked about, the card events' choices) and the Winter, choosing at
random among what the server offers. The moderator acts only when nothing a
player may do moves the game on, and each time is reported.

Findings:
  CRASH      an answer 5xx from the server
  MENU       the action menu offers a choice the same action then refuses
  STUCK      a step no player could answer (the moderator closed or skipped it)
  MODERATOR  a step of the normal flow only the moderator may take
  REFUSED    the refusals the players met, counted (to read, not all are faults)

The random player is simple: a STUCK may be the script's own limit (it did not
find the answer a person would). Each finding names the route, the step and the
server's words, to check by hand.
"""
import argparse
import collections
import copy
import hashlib
import json
import os
import random
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
FACTIONS = ["muslim", "portugal", "spain", "france"]


def run_game(seed: int, turns: int, impulses: int, findings: list, refused: collections.Counter, log) -> dict:
    url = f"sqlite:///{tempfile.mkdtemp(prefix='castle-tm-audit-')}/audit.db"
    os.environ["DATABASE_URL"] = url
    os.environ.setdefault("SECRET_KEY", "castle-audit-secret")
    os.environ.setdefault("ENVIRONMENT", "test")
    sys.path.insert(0, os.path.dirname(HERE))
    from app.database import Base, SessionLocal, engine
    import app.main as _main
    from fastapi.testclient import TestClient
    from app.castle import models as cm
    from app.castle import rng as _rng
    from tests.seeding import seed_users

    Base.metadata.create_all(bind=engine)
    rnd = random.Random(seed)
    _n = {"i": 0}

    def _seed():
        _n["i"] += 1
        return hashlib.sha256(f"tm_audit/{seed}/{_n['i']}".encode()).digest()
    _rng.new_seed = _seed

    db = SessionLocal()
    try:
        cat = json.load(open(os.path.join(HERE, "data_tm_catalog.json"), encoding="utf-8"))["cards"]
        for c in cat:
            db.add(cm.CastleCard(game_type_code="tm", card_natural_id=c["card_natural_id"], name=c["name"],
                                 card_type=c["card_type"], deck_type="main", ops_value=c["ops_value"],
                                 ops_value_headline=c.get("ops_value_headline"),
                                 is_home_card=c["card_type"] == "home", home_card_faction=c.get("home_card_faction"),
                                 available_from_turn=c["available_from_turn"],
                                 after_event_action=c["after_event_action"],
                                 mandatory_event=c["card_type"] == "mandatory"))
        for k in range(14):        # resources (not in the card list): to pay ransoms, as benefits
            db.add(cm.CastleCard(game_type_code="tm", card_natural_id=f"TM-{600 + k}", name=f"naval resource {k}",
                                 card_type="resource", deck_type="naval", ops_value=1 + k % 3))
        for k in range(8):
            db.add(cm.CastleCard(game_type_code="tm", card_natural_id=f"TM-{650 + k}", name=f"caravan resource {k}",
                                 card_type="resource", deck_type="caravan", ops_value=1 + k % 2))
        db.commit()
        users = seed_users(db)
    finally:
        db.close()

    stats = collections.Counter()
    with TestClient(_main.app) as client:
        def api(who, method, path, **kw):
            h = {"Authorization": f"Bearer {users[who]['token']}"}
            return client.request(method, f"/api/castle{path}", headers=h, **kw)

        seat = {f: f"p{i + 1}" for i, f in enumerate(FACTIONS)}
        players = [{"faction": f, "user_id": users[seat[f]]["id"]} for f in FACTIONS] + \
                  [{"faction": "moderator", "user_id": users["admin"]["id"]}]
        r = api("admin", "POST", "/games", json={"game_type_code": "tm", "name": f"audit {seed}", "players": players})
        r.raise_for_status()
        gid = r.json()["id"]
        where = {"turn": 1, "phase": "setup"}

        def finding(kind, what, detail=""):
            key = (kind, what, str(detail)[:1200])
            findings.append({"kind": kind, "what": what, "detail": str(detail)[:1200], "seed": seed,
                             "turn": where["turn"], "phase": where["phase"], "key": key})

        def act(f, method, path, **kw):
            """A request by a player (f a faction) or by the moderator (f == 'moderator')."""
            p = kw.pop("params", {}) or {}
            p.setdefault("faction", f)
            who = "admin" if f == "moderator" else seat[f]
            res = api(who, method, path, params=p, **kw)
            route = re.sub(r"/\d+", "/{id}", path.split(f"/games/{gid}", 1)[-1]) or "/"
            if res.status_code >= 500:
                finding("CRASH", f"{method} {route}", res.text[:300])
            elif res.status_code >= 400:
                try:
                    why = str(res.json().get("detail"))
                except Exception:          # noqa: BLE001
                    why = res.text
                refused[(f"{method} {route}", re.sub(r"\d+", "N", why)[:140])] += 1
            else:
                stats["accepted"] += 1
            return res

        def moderator(path, what, method="POST", **kw):
            finding("MODERATOR", what, path)
            return act("moderator", method, path, **kw)

        def game():
            return api("admin", "GET", f"/games/{gid}").json()

        def gv():
            return game().get("game_variables") or {}

        def hand(f):
            res = api(seat[f], "GET", f"/games/{gid}/hand", params={"faction": f})
            return [c for c in (res.json() if res.status_code == 200 else []) if c.get("state") == "in_hand"]

        # ── answering what the server asks ──────────────────────────────────
        def answer_event():
            """A card event waiting for its player's choices: a random legal answer."""
            for _ in range(12):
                g = gv()
                pend = g.get("tm_event") if isinstance(g.get("tm_event"), dict) and g["tm_event"].get("nid") else None
                if not pend:
                    return
                from app.castle.games.tm import events as EV
                by = EV.asks(pend)
                form = pend.get("form") or {}
                done = False
                why = ""
                for _try in range(14):
                    ans = {}
                    style = ("least" if _try == 0 else "first" if _try == 1 else "random")   # as a person might: none, the same, any
                    for fld in form.get("fields") or []:
                        lo, hi = int(fld.get("min", 1)), int(fld.get("max", 1))
                        if fld.get("hand"):
                            h = fld["hand"]
                            cards = [c for c in hand(h["of"]) if h.get("of") in seat
                                     and (h.get("resources") or c.get("deck_type", "main") == "main")]   # the resources only when asked
                            ex = set(h.get("exclude") or [])
                            cards = [c for c in cards if not ("home" in ex and c.get("card", {}).get("is_home_card"))
                                     and not ("mandatory" in ex and c.get("card", {}).get("mandatory_event"))
                                     and (not h.get("only") or c["id"] in h["only"])]
                            ids = [c["id"] for c in cards]
                        else:
                            ids = [o["value"] for o in fld.get("options") or []]
                        k = min(len(ids), lo if style == "least" else rnd.randint(lo, max(lo, hi)))
                        if style == "first" and k < 1 and ids:
                            k = 1
                        ans[fld["key"]] = (ids[:k] if style != "random" else rnd.sample(ids, k)) if k else []
                        if hi == 1 and ans[fld["key"]]:
                            ans[fld["key"]] = ans[fld["key"]][0]
                    if by not in seat:
                        break
                    res = act(by, "POST", f"/games/{gid}/tm/event", json={"action": "answer", "answers": ans})
                    if res.status_code < 300:
                        done = True
                        break
                    why = res.text[:200]
                if not done:
                    finding("STUCK", f"event {pend.get('nid')} waiting for {by}", (form.get("title") or "") + " / " +
                            "; ".join(f"{x.get('key')}[{x.get('min')}-{x.get('max')}] {len(x.get('options') or [])} options"
                                      for x in form.get("fields") or []) + " / last refusal: " + why)
                    moderator(f"/games/{gid}/tm/event", f"event {pend.get('nid')} done by hand", json={"action": "skip"})

        def last_logs(n):
            r = api("admin", "GET", f"/games/{gid}/log")
            d = r.json() if r.status_code == 200 else []
            return [(x.get("action_type"), x.get("action_data")) for x in d[-n:] if isinstance(x, dict)]

        def answer_engagement():
            """A move into the enemy, a battle, an assault, a naval combat or a piracy
            being resolved: each player asked answers, as a person might."""
            from app.castle.games.tm import battle as B
            from app.castle.games.tm import engagement as E
            for _ in range(80):
                g = gv()
                st = g.get("tm_engagement")
                if not st or st.get("step") in (None, "done"):
                    return
                waiting = [p for p in st.get("waiting") or [] if p in seat]
                if st.get("hidden_wait"):       # a card window: each player asks, in private, whether he is asked
                    waiting = [p for p in FACTIONS
                               if (api(seat[p], "GET", f"/games/{gid}/tm/engagement/mine", params={"faction": p}).json() or {}).get("asked")]
                if not waiting:
                    if st.get("waiting"):
                        finding("STUCK", f"engagement step {st.get('step')} waits for {st.get('waiting')}", "")
                    else:
                        finding("STUCK", f"engagement step {st.get('step')} waits for nobody",
                                json.dumps({k: st.get(k) for k in ("kind", "step", "pending", "from", "to", "powers")}, default=str)[:400]
                                + " | last: " + json.dumps(last_logs(4), default=str)[:600])
                    moderator(f"/games/{gid}/tm/engagement", f"engagement closed at {st.get('step')}",
                              json={"action": "close", "data": {}})
                    return
                p = waiting[0]
                ctx = st.get("pending") or {}
                cands = [("pass", {}), ("decline", {}), ("done", {}), ("no_charge", {}), ("stay", {}), ("on", {}),
                         ("relief", {}), ("withdraw", {})]
                step = st.get("step") or ""
                if ctx.get("destinations"):
                    cands.append(("retreat", {"to": ctx["destinations"][0], "inside": []}))
                    cands.append(("", {"to": ctx["destinations"][0], "inside": []}))
                if ctx.get("options"):
                    cands.append(("order", {"power": ctx["options"][0]}))
                if step == "b_losses" and st.get("loss_queue"):
                    lo = st["loss_queue"][0]
                    opts = B.loss_options(g, lo["space"], lo["powers"], lo["n"], lo["first_cav"], lo.get("half", True))
                    if opts:
                        cands.insert(0, ("losses", {"picks": opts[0]}))
                if ctx.get("ask") == "losses" or step == "losses":
                    n = ctx.get("n") or ((st.get("losses") or {}).get("n")) or 0
                    avail = [dict(x) for x in (ctx.get("avail") or []) if x.get("cls")]
                    if not avail and st.get("losses"):
                        lo = st["losses"]
                        avail = [dict(x) for x in E.picks_of(g, lo["space"], lo["powers"]) if x.get("cls")]
                    picks, left = [], n
                    for x in avail:
                        if left <= 0:
                            break
                        t = min(left, x.get("n", 0))
                        if t:
                            picks.append(dict(x, n=t))
                            left -= t
                    cands.insert(0, ("losses", {"picks": picks}))
                if ctx.get("ids") and ctx.get("keep") is not None:
                    cands.append(("keep", {"keep": ctx["ids"][:ctx["keep"]]}))
                if ctx.get("awards") is not None or "awards" in step:
                    cands.append(("awards", {"awards": ctx.get("awards") or []}))
                if ctx.get("leaders"):
                    cands.append(("leader", {"leader": ctx["leaders"][0]}))
                if step.startswith("m_"):
                    cands += [("field", {}), ("refuge", {})]
                moved = False
                why = []
                for action, data in cands:
                    if not action:
                        continue
                    res = api(seat[p], "POST", f"/games/{gid}/tm/engagement", params={"faction": p},
                              json={"action": action, "data": data})
                    if res.status_code >= 500:
                        finding("CRASH", f"POST /tm/engagement {action} at {step}", res.text[:300])
                    if res.status_code < 300:
                        moved = True
                        stats["engagement_answers"] += 1
                        break
                    why.append(f"{action}: {res.text[:90]}")
                if not moved:
                    finding("STUCK", f"engagement step {step}: no answer found for {p}",
                            json.dumps({k: v for k, v in ctx.items() if k != "avail"})[:250] + " / " + " | ".join(dict.fromkeys(why))[:700])
                    moderator(f"/games/{gid}/tm/engagement", f"engagement closed at {step}",
                              json={"action": "close", "data": {}})
                    return

        def settle():
            for _ in range(5):
                g = gv()
                busy = False
                if isinstance(g.get("tm_event"), dict) and g["tm_event"].get("nid"):
                    answer_event()
                    busy = True
                st = g.get("tm_engagement")
                if st and st.get("step") not in (None, "done"):
                    answer_engagement()
                    busy = True
                if g.get("tm_plague"):
                    finding("STUCK", "a Plague move waits for its losses", "")
                    moderator(f"/games/{gid}/mod/clear-pending", "plague cleared", json={"key": "tm_plague", "reason": "audit"})
                    busy = True
                if not busy:
                    return

        # ── the action menu, checked against the action itself ──────────────
        def check_menu(f, menu):
            """Every choice the menu offers must be one the action then carries out."""
            from app.castle.games.tm import actions as A
            g = gv()
            turn = game().get("current_turn") or 1
            left = (menu.get("budget") or {}).get("left") or 0
            for a in menu.get("actions") or []:
                if not a.get("server") or a.get("why_not") or a["key"] not in A.SERVER:
                    continue
                for o in a.get("choices") or []:
                    if o.get("cp") is not None and o["cp"] > left:
                        continue
                    if a.get("cost") is not None and (a.get("cost_min") or a["cost"]) > left and not a.get("free"):
                        continue
                    stats["menu_choices_checked"] += 1
                    try:
                        A.execute(copy.deepcopy(g), turn, f, a["key"], o["value"], pick=lambda xs: sorted(xs)[0])
                        if o.get("full"):
                            finding("MENU", f"{a['key']} at {o.get('label')} marked without counters, but it builds", f"{f}: {o['full']}")
                    except A.Refused as e:
                        if not o.get("full"):
                            finding("MENU", f"{a['key']} at {o.get('label')}", f"{f}: {e}")
                    except Exception as e:     # noqa: BLE001
                        finding("CRASH", f"actions.execute {a['key']} at {o.get('label')}", f"{f}: {type(e).__name__}: {e}")

        def a_move(f):
            """A land or sea move of one of this player's stacks to a neighbouring place."""
            from app.castle.games.tm import engagement as E
            from app.castle.games.tm import spring as SP
            from app.castle.games.tm.diplomacy import player_of
            g = gv()
            ms = g.get("tm_markers") or []
            mine = collections.defaultdict(lambda: collections.Counter())
            for m in ms:
                if m.get("kind") != "unit":
                    continue
                cls = SP._cls(m)
                if not cls or player_of(cls.split("|")[0]) != f or m.get("lent_to"):
                    continue
                mine[m.get("space")][cls] += int(m.get("v") or 1)
            places = [s for s in mine if s and "." not in s and not s.startswith(("war_", "dungeon", "turn_track"))]
            if not places:
                return None
            frm = rnd.choice(places)
            try:
                nbr = sorted(E.neighbours(frm, passes=rnd.random() < 0.3))
            except Exception as e:             # noqa: BLE001
                finding("CRASH", "engagement.neighbours", f"{frm}: {e}")
                return None
            if not nbr:
                return None
            to = rnd.choice(nbr)
            picks = [{"cls": c, "n": n if rnd.random() < 0.7 else max(1, n // 2)} for c, n in mine[frm].items()]
            picks += [{"item": {"kind": "leader", "id": m["id"]}} for m in ms
                      if m.get("kind") == "leader" and m.get("space") == frm and rnd.random() < 0.8]
            stats["moves_tried"] += 1
            res = act(f, "POST", f"/games/{gid}/tm/move", json={"from": frm, "to": to, "picks": picks})
            if res.status_code < 300:
                stats["moves_done"] += 1
            return res

        def impulse(f):
            """One impulse of player f: a card, then actions while its CP last."""
            cards = hand(f)
            if not cards:
                return act(f, "POST", f"/games/{gid}/end-turn")
            c = rnd.choice(cards)
            kind = "event" if rnd.random() < 0.3 else "ops"
            res = act(f, "POST", f"/games/{gid}/cards/{c['id']}/play", json={"play_type": kind, "notes": "audit"})
            if res.status_code >= 300 and kind == "event":
                res = act(f, "POST", f"/games/{gid}/cards/{c['id']}/play", json={"play_type": "ops", "notes": "audit"})
            if res.status_code >= 300:
                return act(f, "POST", f"/games/{gid}/end-turn")
            stats["cards_played"] += 1
            settle()
            for _ in range(6):
                m = act(f, "GET", f"/games/{gid}/tm/actions")
                if m.status_code >= 300:
                    break
                menu = m.json()
                check_menu(f, menu)
                left = (menu.get("budget") or {}).get("left") or 0
                if left <= 0:
                    break
                doable = [(x["key"], o["value"]) for x in menu.get("actions") or [] if x.get("server") and not x.get("why_not")
                          for o in x.get("choices") or [] if not o.get("full") and (o.get("cp") is None or o["cp"] <= left)
                          and (x.get("cost") is None or (x.get("cost_min") or x["cost"]) <= left or x.get("free"))]
                roll = rnd.random()
                if doable and roll < 0.45:
                    k, v = rnd.choice(doable)
                    r2 = act(f, "POST", f"/games/{gid}/tm/actions", json={"action": k, "choice": v})
                    if r2.status_code < 300:
                        stats["actions_done"] += 1
                elif roll < 0.9:
                    a_move(f)
                else:
                    break
                settle()
            return res

        def current_player():
            g = game()
            st = (g.get("game_variables") or {}).get("tm_impulse") or {}
            if st.get("turn") == (g.get("current_turn") or 1) and st.get("current"):
                return st["current"]
            return None

        # ── the phases ──────────────────────────────────────────────────────
        def diplomacy():
            for _ in range(30):
                d = api("admin", "GET", f"/games/{gid}/diplomacy")
                if d.status_code != 200 or d.json().get("status") != "active":
                    return
                d = d.json()
                cur = d.get("current_proposer_faction")
                if cur not in seat:
                    return
                for pr in d.get("proposals") or []:
                    if pr.get("to_faction") == cur and pr.get("status") == "pending":
                        act(cur, "POST", f"/games/{gid}/diplomacy/proposals/{pr['id']}/respond", json={"accept": rnd.random() < 0.5})
                act(cur, "POST", f"/games/{gid}/diplomacy/end-round")

        def tm_view(f=None):
            r = api(seat[f] if f else "admin", "GET", f"/games/{gid}/tm/diplomacy", params={"faction": f} if f else {})
            return r.json() if r.status_code == 200 and isinstance(r.json(), dict) else None

        def ransom_and_war():
            for _ in range(60):
                v = tm_view()
                if not v or v.get("stage") in (None, "done"):
                    return
                if v["stage"] == "ransom":
                    moved = False
                    for c in v.get("captives") or []:
                        if c.get("status") == "open" and c.get("owner") in seat:
                            r = act(c["owner"], "POST", f"/games/{gid}/tm/diplomacy/ransom", json={"leader": c["id"], "action": "keep"})
                            moved = moved or r.status_code < 300
                    for c in v.get("captives") or []:
                        if c.get("status") == "kept" and c.get("captor") in seat and c.get("roll") is None:
                            act(c["captor"], "POST", f"/games/{gid}/tm/diplomacy/benefit", json={"leader": c["id"], "action": "skip"})
                            moved = True
                    if not moved:
                        return
                    continue
                w = v.get("war") or {}
                step, cur = w.get("step"), w.get("current")
                if step == "muslim_join":
                    act("muslim", "POST", f"/games/{gid}/tm/diplomacy/muslim-join", json={"yes": rnd.random() < 0.3})
                    continue
                if step == "intervene":
                    winner = (w.get("cur") or {}).get("winner")
                    if winner in seat:
                        act(winner, "POST", f"/games/{gid}/tm/diplomacy/intervene", json={"yes": False})
                        continue
                    return
                if step == "declare" and cur in seat:
                    body = {"decls": [], "pay_ids": []}
                    if (tm_view(cur) or {}).get("war", {}).get("espionage"):
                        body["espionage"] = {"use": False}
                    act(cur, "POST", f"/games/{gid}/tm/diplomacy/declare", json=body)
                    continue
                return

        last_head = {}

        def headlines():
            for _ in range(30):
                r = api("admin", "GET", f"/games/{gid}/tm/headlines")
                if r.status_code != 200:
                    return
                ph = r.json()
                if ph["status"] == "pending":
                    moved = False
                    for sub in ph["submissions"]:
                        f = sub.get("faction")
                        if sub.get("has_submitted") or f not in seat:
                            continue
                        main = [c for c in hand(f) if c.get("deck_type", "main") == "main"]
                        cs = [c for c in main if not c.get("card", {}).get("is_home_card")] or main
                        if len(cs) < 2:
                            cs = main
                        if len(cs) < 2:
                            finding("STUCK", f"headlines: {f} has fewer than two cards", len(cs))
                            continue
                        heads = [c for c in cs if (c.get("card") or {}).get("card_type") in ("home", "mandatory", "event")]
                        if not heads:
                            finding("STUCK", f"headlines: {f} has no card that may be a Headline",
                                    [(c.get("card") or {}).get("card_type") for c in main])
                            continue
                        for _try in range(4):
                            h = rnd.choice(heads)
                            sp = rnd.choice([c for c in cs if c is not h] or [c for c in main if c is not h])
                            rs = act(f, "POST", f"/games/{gid}/tm/headlines/submit",
                                     json={"headline_card_instance_id": h["id"], "support_card_instance_id": sp["id"]})
                            if rs.status_code < 300:
                                moved = True
                                break
                            last_head["why"] = f"{f} submit: {rs.text[:300]}"
                    if not moved:
                        return
                    continue
                if ph["status"] != "revealed":
                    return
                es = ph.get("extra_state") or {}
                w = es.get("waiting")
                if w in seat:
                    settle()
                    m = act(w, "GET", f"/games/{gid}/tm/actions")
                    if m.status_code < 300:
                        check_menu(w, m.json())
                    act(w, "POST", f"/games/{gid}/tm/headlines/end-impulse")
                    settle()
                    continue
                f = ph.get("current_rank_faction")
                if f not in seat:
                    return
                if es.get("rank2_outcome") == "admin_tradeoff" and not es.get("rank2_admin_tradeoff"):
                    r2 = next((x.get("faction") for x in ph["submissions"] if x.get("rank") == 2), None)
                    if r2 in seat and act(r2, "POST", f"/games/{gid}/tm/headlines/admin-tradeoff",
                                          json={"accept": rnd.random() < 0.5}).status_code < 300:
                        continue
                if ph["current_rank"] == 4:
                    mp = ph.get("minor_powers") or []
                    if not mp or act(f, "POST", f"/games/{gid}/tm/headlines/pick-minor-power",
                                     json={"minor_power": rnd.choice(mp)}).status_code >= 300:
                        return
                    continue
                r = act(f, "POST", f"/games/{gid}/tm/headlines/play-current", json={"notes": "audit"})
                if r.status_code >= 300:
                    last_head["why"] = f"{f} play-current: {r.text[:300]} | extra: {json.dumps(es, default=str)[:300]}"
                    return
                settle()

        def spring():
            for _ in range(40):
                v = api("admin", "GET", f"/games/{gid}/tm/spring").json() or {}
                cur, stage = v.get("current"), v.get("stage")
                if stage not in ("naval", "troops") or cur not in seat:
                    return
                mine = api(seat[cur], "GET", f"/games/{gid}/tm/spring", params={"faction": cur}).json() or {}
                if stage == "naval":
                    o = mine.get("naval") or {}
                    out, oceans = o.get("out") or [], o.get("oceans") or []
                    body = {"frm": rnd.choice(out)["id"], "to": rnd.choice(oceans)["id"]} if out and oceans and rnd.random() < 0.5 \
                        else {"frm": None, "to": None}
                    if act(cur, "POST", f"/games/{gid}/tm/spring/naval", json=body).status_code >= 300 and body["frm"]:
                        act(cur, "POST", f"/games/{gid}/tm/spring/naval", json={"frm": None, "to": None})
                    continue
                plans = []
                for row in mine.get("troops") or []:
                    keys = [k for k in row.get("keys") or [] if k.get("dests") and k.get("classes")]
                    if not keys or rnd.random() < 0.3:
                        plans.append({"power": row["power"], "skip": True})
                        continue
                    k = rnd.choice(keys)
                    c = rnd.choice(k["classes"])
                    if c.get("needs_multi"):
                        plans.append({"power": row["power"], "skip": True})
                        continue
                    plans.append({"power": row["power"], "origin": k["id"], "units": {c["cls"]: c["options"][0]},
                                  "leaders": [], "dest": rnd.choice(k["dests"])["id"]})
                if act(cur, "POST", f"/games/{gid}/tm/spring/deploy", json={"plans": plans}).status_code >= 300:
                    if act(cur, "POST", f"/games/{gid}/tm/spring/deploy",
                           json={"plans": [{"power": p["power"], "skip": True} for p in plans]}).status_code >= 300:
                        finding("STUCK", f"spring deployment: {cur} cannot even skip", "")
                        return

        def preludes():
            where["phase"] = "diplomacy"
            diplomacy()
            for f in FACTIONS:
                act(f, "POST", f"/games/{gid}/tm/espionage/t1-ready", json={})
            ransom_and_war()
            if (tm_view() or {}).get("stage") not in (None, "done"):
                finding("STUCK", f"diplomacy stage {(tm_view() or {}).get('stage')} left open", "")
                moderator(f"/games/{gid}/tm/diplomacy/skip", "diplomacy skipped", json={})
            where["phase"] = "headlines"
            last_head.clear()
            headlines()
            r = api("admin", "GET", f"/games/{gid}/tm/headlines")
            if r.status_code == 200 and r.json().get("status") in ("pending", "revealed"):
                finding("STUCK", f"headlines left {r.json().get('status')}", f"rank {r.json().get('current_rank')}: {last_head.get('why', '')}")
            where["phase"] = "spring"
            spring()
            v = api("admin", "GET", f"/games/{gid}/tm/spring").json() or {}
            if v.get("stage") in ("naval", "troops"):
                finding("STUCK", f"spring left at {v.get('stage')} ({v.get('current')})", "")
                moderator(f"/games/{gid}/tm/spring/skip", "spring skipped", json={})

        last_pass = {}

        def pass_out(f):
            """A player passes; if the server asks for a card first, it is played."""
            for _ in range(5):
                r = act(f, "POST", f"/games/{gid}/end-turn")
                if r.status_code < 300 or "already passed" in r.text:
                    return True
                m = re.search(r"Must play before passing: ([^\"]+?)\"", r.text)
                cards = hand(f)
                if m and cards:
                    names = [x.strip() for x in m.group(1).split(",")]
                    c = next((c for c in cards if c.get("card", {}).get("name") in names), cards[0])
                    if act(f, "POST", f"/games/{gid}/cards/{c['id']}/play", json={"play_type": "ops", "notes": "audit"}).status_code >= 300:
                        act(f, "POST", f"/games/{gid}/cards/{c['id']}/play", json={"play_type": "event", "notes": "audit"})
                    settle()
                    continue
                m = re.search(r"Discard (\d+) before passing", r.text)
                if m and cards:
                    for c in [c for c in cards if not c.get("card", {}).get("is_home_card")][:int(m.group(1))]:
                        act(f, "POST", f"/games/{gid}/cards/{c['id']}/discard-hand")
                    continue
                last_pass[f] = r.text[:300]
                return False
            last_pass[f] = "still asked to play or discard after 5 tries: " + r.text[:250]
            return False

        def action_phase():
            where["phase"] = "action"
            done = set()
            for _ in range(impulses):
                f = current_player()
                if f is None:
                    live = [x for x in FACTIONS if x not in done]
                    if not live:
                        break
                    f = live[0]
                if f in done:
                    break
                cards = hand(f)
                if not cards or (len(cards) <= 1 and rnd.random() < 0.5) or rnd.random() < 0.04:
                    if pass_out(f):
                        done.add(f)
                        stats["passes"] += 1
                        continue
                impulse(f)
            for f in FACTIONS:
                if f not in done and not pass_out(f):
                    finding("STUCK", f"{f} cannot pass at the end of the Action Phase", last_pass.get(f, ""))

        def res_choice(it, p):
            """A legal answer to a winter choice: the militia that disband, each resource's result."""
            if it["key"].startswith("disband:"):
                pool = [sid for sid, n in (it.get("eligible") or {}).items() for _ in range(int(n))]
                rnd.shuffle(pool)
                out = {}
                for sid in pool[:int(p.get("lost") or 0)]:
                    out[sid] = out.get(sid, 0) + 1
                return out
            cols, left = list(p.get("colonies") or []), list(p.get("left") or [])
            if it["key"].startswith("caravan:"):
                return {cols[0]: rnd.choice(left)} if cols and left else {}
            rnd.shuffle(left)
            return dict(zip(cols, left))

        def winter():
            where["phase"] = "winter"
            settle()
            for f in FACTIONS:      # can a player do the forced events, the rolls and the advance?
                r = act(f, "POST", f"/games/{gid}/tm/apply-forced-events")
                if r.status_code < 300:
                    break
            else:
                moderator(f"/games/{gid}/tm/apply-forced-events", "apply forced events")
            settle()
            for _ in range(60):
                rs = api("admin", "GET", f"/games/{gid}/tm/resources")
                todo = [it for it in (rs.json().get("items") if rs.status_code == 200 else []) if not it.get("done")]
                if not todo:
                    break
                progressed = False
                # rule 18's order: each item by its player; those CASTLE rolls itself after the fleets wait
                for it in sorted(todo, key=lambda it: (bool(it.get("auto_wait")), bool(it.get("pending")))):
                    who = it.get("player") or it.get("faction")
                    if who not in seat:
                        continue
                    p = it.get("pending")
                    if p:
                        r = act(who, "POST", f"/games/{gid}/tm/resources/assign", json={"key": it["key"], "assign": res_choice(it, p)})
                    elif it.get("auto_wait"):
                        continue
                    else:
                        r = act(who, "POST", f"/games/{gid}/tm/resources/roll", json={"key": it["key"]})
                    if r.status_code < 300:
                        stats["winter_steps"] += 1
                        progressed = True
                        settle()
                        break
                if progressed:
                    continue
                it = todo[0]
                finding("STUCK", f"winter item {it.get('kind')} no player can do"
                        + (" (waits for CASTLE)" if it.get("auto_wait") else " (a choice pending)" if it.get("pending") else ""),
                        json.dumps({k: it.get(k) for k in ("key", "label", "pending")}, default=str)[:300])
                r = moderator(f"/games/{gid}/tm/resources/roll", f"winter roll {it.get('kind')}", json={"key": it["key"]})
                if r.status_code >= 300:
                    moderator(f"/games/{gid}/tm/resources/by-hand", f"winter item {it.get('kind')} by hand", json={"key": it["key"]})
                settle()
            rp = api("admin", "GET", f"/games/{gid}/tm/replacements")
            if rp.status_code == 200:
                info = rp.json()
                for f in info.get("pending") or []:
                    picks = {}
                    for pw, o in ((info.get("options") or {}).get(f) or {}).items():
                        sp = o.get("spaces") or []
                        picks[pw] = ({"space": rnd.choice(sp), "kind": rnd.choice(o.get("kinds") or [None])} if sp else {"space": "none"})
                    if f in seat:
                        act(f, "POST", f"/games/{gid}/tm/replacements", json={"faction": f, "picks": picks})
            for f in FACTIONS:
                if act(f, "POST", f"/games/{gid}/advance-turn").status_code < 300:
                    return
            moderator(f"/games/{gid}/advance-turn", "advance the turn")

        for t in range(turns):
            where["turn"] = game().get("current_turn") or t + 1
            preludes()
            action_phase()
            winter()
            g = game()
            log(f"  seed {seed}: turn {where['turn']} done -> turn {g.get('current_turn')}, {g.get('status')}, "
                f"{dict(stats)}")
            if g.get("status") != "active":
                break
    return dict(stats)


def report(findings: list, refused: collections.Counter, stats: list, args) -> str:
    out = ["# TM audit", "",
           f"{args.games} game(s) from seed {args.seed}, up to {args.turns} turn(s) each, at most {args.impulses} impulses a turn.", ""]
    tot = collections.Counter()
    for s in stats:
        tot.update(s)
    out.append("Played: " + ", ".join(f"{k} {v}" for k, v in sorted(tot.items())))
    out.append("")
    for kind in ("CRASH", "MENU", "STUCK", "MODERATOR"):
        rows = collections.Counter((f["what"], f["detail"]) for f in findings if f["kind"] == kind)
        out.append(f"## {kind} ({sum(rows.values())})")
        out.append("")
        if not rows:
            out.append("None.")
        for (what, detail), n in rows.most_common():
            eg = next(f for f in findings if f["kind"] == kind and f["what"] == what and f["detail"] == detail)
            out.append(f"- x{n} **{what}** (seed {eg['seed']}, turn {eg['turn']}, {eg['phase']}): {detail}")
        out.append("")
    out.append(f"## REFUSED ({sum(refused.values())})")
    out.append("")
    for (route, why), n in refused.most_common(60):
        out.append(f"- x{n} `{route}`: {why}")
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="tm_audit")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--games", type=int, default=2)
    ap.add_argument("--turns", type=int, default=3)
    ap.add_argument("--impulses", type=int, default=40, help="impulses per Action Phase at most")
    ap.add_argument("--out", required=True)
    ap.add_argument("--one", type=int, default=None, help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    if a.one is not None:          # one game, in this process: its findings to a file
        findings, refused = [], collections.Counter()
        try:
            st = run_game(a.one, a.turns, a.impulses, findings, refused, lambda m: print(m, flush=True))
        except Exception as e:      # noqa: BLE001 - the audit reports, it does not stop
            import traceback
            st = {}
            findings.append({"kind": "CRASH", "what": "the audit script itself", "detail": f"{type(e).__name__}: {e} "
                             + traceback.format_exc()[-400:], "seed": a.one, "turn": "?", "phase": "?"})
            print(traceback.format_exc(), flush=True)
        for f in findings:
            f.pop("key", None)
        json.dump({"findings": findings, "refused": [[list(k), n] for k, n in refused.items()], "stats": st},
                  open(a.out, "w", encoding="utf-8"))
        return 0
    import subprocess
    findings, refused, stats = [], collections.Counter(), []
    for s in range(a.seed, a.seed + a.games):
        print(f"game seed {s}", flush=True)
        part = tempfile.mktemp(prefix=f"tm-audit-{s}-", suffix=".json")
        subprocess.run([sys.executable, "-m", "tests.tm_audit", "--one", str(s), "--turns", str(a.turns),
                        "--impulses", str(a.impulses), "--out", part], cwd=os.path.dirname(HERE), check=False)
        try:
            d = json.load(open(part, encoding="utf-8"))
        except (OSError, ValueError):
            findings.append({"kind": "CRASH", "what": "the audit script itself", "detail": "no result", "seed": s,
                             "turn": "?", "phase": "?"})
            continue
        findings += d["findings"]
        stats.append(d["stats"])
        for k, n in d["refused"]:
            refused[tuple(k)] += n
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(report(findings, refused, stats, a))
    print(f"report: {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
