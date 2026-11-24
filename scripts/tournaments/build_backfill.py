"""Build backend/app/data/tournament_backfill.json from the CSV snapshot of the
three tournament Google Sheets (IHISC, IHISL, IHIST) kept in ./sheets.

What it extracts, per edition (series code + season):
  games       code -> stage (round / group / play-in / final), table moderator,
              and the seats with position and VP (used only to check the site)
  players     name -> notes, cup round (the ➡️ column), DISQ, license,
              status (waiting list, withdrawn)
  subs        player + game codes + turn, read from the notes
              ("Substitution in C026 and C054 in Turn 1", "Forfeited from C027-Papacy in Turn 5")
  rules       the Rules tab, for the edition the sheet is currently running

Refresh the snapshot with  python3 scripts/tournaments/build_backfill.py --download
(the sheets are shared by link, so the CSV export needs no credentials).
"""
from __future__ import annotations

import csv
import json
import re
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
SHEETS = HERE / "sheets"
OUT = HERE.parent.parent / "backend" / "app" / "data" / "tournament_backfill.json"

CUP, LEAGUE, TRILOGY = (
    "1TP2ZUQ1NyB2m94p1fq6SuRZd3NiikOUxISqXs7nHNeM",
    "1tcbIRYBRNXMZxwmifFOBcZjU1om9RUSDdZtn5VP9Mbc",
    "1Dt6bj-pS5KtLNu1JTHuVXwK1ddE12l7P0FkfEU3AIDE",
)
TABS = {  # file stem -> (spreadsheet, gid)
    "cup_welcome": (CUP, 1274617775), "cup_stand2": (CUP, 764608066), "cup_sched2": (CUP, 1830245255),
    "cup_rules": (CUP, 511085934), "cup_stand1": (CUP, 688444014), "cup_sched1": (CUP, 1711112583),
    "lg_welcome": (LEAGUE, 1274617775), "lg_sched2": (LEAGUE, 1711112583), "lg_stand2": (LEAGUE, 752591657),
    "lg_rules": (LEAGUE, 511085934), "lg_sched1": (LEAGUE, 209890270), "lg_stand1": (LEAGUE, 1682834242),
    "tr_welcome": (TRILOGY, 1274617775), "tr_stand1": (TRILOGY, 688444014), "tr_sched1": (TRILOGY, 1711112583),
    "tr_rules": (TRILOGY, 511085934),
}

CODE_RE = re.compile(r"^([CLT])(\d{1,3})$")
DATE_HEADERS = {"📅", "End Date"}
VICTORY = {"🥇": "standard", "⚔️": "military", "✝️": "religious", "👑": "domination",
           "⏳": "time_limit", "🙏": "catholic_rebellion"}


def download() -> None:
    SHEETS.mkdir(exist_ok=True)
    for stem, (sid, gid) in TABS.items():
        url = f"https://docs.google.com/spreadsheets/d/{sid}/export?format=csv&gid={gid}"
        (SHEETS / f"{stem}.csv").write_bytes(urllib.request.urlopen(url, timeout=60).read())
        print("downloaded", stem)


def rows(stem: str) -> list[list[str]]:
    with open(SHEETS / f"{stem}.csv", newline="", encoding="utf-8") as f:
        return [[c.strip() for c in r] for r in csv.reader(f)]


def code_of(s: str) -> str | None:
    m = CODE_RE.match(s.strip().rstrip("?"))
    return f"{m.group(1)}{int(m.group(2)):03d}" if m else None


def stage_name(s: str) -> str:
    s = s.strip().rstrip("?").strip()
    return "Final" if s.upper() == "FINAL" else s


def is_name(s: str) -> bool:
    return bool(s) and not s.startswith("#") and not re.fullmatch(r"[\d.,]+", s) and "Winner" not in s


def num(s: str):
    s = s.replace(",", "")
    try:
        return int(float(s))
    except ValueError:
        return None


def schedule(stem: str) -> list[dict]:
    """Tables with a game code: stage, moderator and seats (name, position, VP)."""
    out, date_idx, vt_idx = [], None, None
    for r in rows(stem):
        if any(c in DATE_HEADERS for c in r):          # a header row (the trilogy repeats it per round)
            date_idx = next(i for i, c in enumerate(r) if c in DATE_HEADERS)
            vt_idx = next((i for i, c in enumerate(r) if c == "Type of Victory"), None)
            continue
        code = code_of(r[0]) if r else None
        if not code or len(r) < 2:
            continue
        seats = []
        i = 3
        last = (vt_idx - 1) if vt_idx else len(r)
        while i < min(len(r), last):
            if is_name(r[i]):
                seats.append({"name": r[i], "position": num(r[i + 1]) if i + 1 < len(r) else None,
                              "vp": num(r[i + 2]) if i + 2 < len(r) else None})
                i += 4
            else:
                i += 1
        mod = None
        if date_idx is not None:
            mod = next((c for c in r[date_idx + 1:] if is_name(c)), None)
        vt = r[vt_idx] if vt_idx is not None and vt_idx < len(r) else ""
        # The six seats in faction order (each takes four columns from the fourth):
        # a player, a text such as "Group 3 Winner", or nothing yet. The import
        # turns the tables not on the site into planned tables with it.
        plan = []
        for k in range(6):
            c = r[3 + 4 * k].strip() if 3 + 4 * k < len(r) else ""
            plan.append("" if c.startswith("#") else c)
        out.append({
            "code": code, "stage": stage_name(r[1]), "moderator": mod, "seats": seats,
            "plan": plan if any(plan) and not any(st["position"] for st in seats) else None,
            "turn": num(r[vt_idx - 1]) if vt_idx and vt_idx - 1 < len(r) else None,
            "victory_type": next((v for k, v in VICTORY.items() if vt.startswith(k)), None),
        })
    return out


def subs_from_note(name: str, note: str) -> list[dict]:
    """'Substitution in C026 and C054 in Turn 1' -> the substitution turn of those games."""
    m = re.search(r"turn\s*(\d+)", note, re.I)
    if not m or not re.search(r"substitut|forfeit|kicked|disqualif|left|entered", note, re.I):
        return []
    codes = [code_of(c) for c in re.findall(r"\b([CLT]\d{2,3})\b", note)]
    return [{"player": name, "codes": [c for c in codes if c], "turn": int(m.group(1))}] if codes else []


FACTION_WORDS = {"ottoman": "ottoman", "otto": "ottoman", "haps": "hapsburg", "hapsburg": "hapsburg",
                 "eng": "england", "england": "england", "france": "france", "fra": "france", "papacy": "papacy",
                 "pap": "papacy", "prot": "protestant", "protestant": "protestant", "muslim": "muslim",
                 "spain": "spain", "portugal": "portugal", "hre": "hre"}


def forfeits_from_note(name: str, note: str) -> list[dict]:
    """'Forfeited from C029-France and C043-Ottoman in Turn 3' (or 'Disqualified in T04 -
    Muslim (turn 5)') -> the seats the player left."""
    if not re.search(r"forfeit|kicked|left|disqualif", note, re.I):
        return []
    m = re.search(r"turn\s*(\d+)", note, re.I)
    out = []
    for code, word in re.findall(r"\b([CLT]\d{2,3})\s*(?:-\s*|\(\s*)([A-Za-z]+)", note):
        fac = FACTION_WORDS.get(word.lower().rstrip("s")) or FACTION_WORDS.get(word.lower())
        if fac:
            out.append({"player": name, "code": code_of(code), "faction": fac, "turn": int(m.group(1)) if m else None})
    return out


def helped(players: dict) -> list[dict]:
    """'C011: Helped ending the game after Turn 5', 'Helped finishing C038-Hapsburgs in
    Turn 7', 'Also helped ending T16 (T8-Pap)' -> who only helped to finish which table
    (the result does not count for them), with the power when the note gives it."""
    out = []
    for name, p in players.items():
        note = p.get("notes") or ""
        if not re.search(r"helped (ending|finishing|to (end|finish))", note, re.I):
            continue
        m = re.search(r"\b([CLT]\d{2,3})\b(?:\s*-\s*([A-Za-z]+))?", note)
        if not m:
            continue
        word = (m.group(2) or "").lower()
        fac = FACTION_WORDS.get(word.rstrip("s")) or FACTION_WORDS.get(word)
        out.append({"player": name, "code": code_of(m.group(1)), "faction": fac})
    return out


# League and Cup Season 1 gave 7, 4, 2, 1, 0, 0 points per place (the sheets' Points
# columns); from Season 2 on, the standard 10000, 1000, 100, 10, 1, 0
SEASON1_POINTS = "7,4,2,1,0,0"


def standings_rounds(stem: str) -> tuple[dict, list]:
    """Cup and Swiss standings: round (➡️), DISQ and notes per player."""
    players, subs, hdr = {}, [], None
    for r in rows(stem):
        if "🏷️" in r or "Player Name" in r:
            hdr = r
            name_i = r.index("🏷️") if "🏷️" in r else r.index("Player Name")
            round_i = next((i for i, c in enumerate(r) if c in ("➡️", "Round")), None)
            rcols = [i for i, c in enumerate(r) if re.fullmatch(r"R\d+[ab]?", c)]
            notes_i = r.index("Notes") if "Notes" in r else (max(rcols) + 1 if rcols else len(r))
            continue
        if not hdr or len(r) <= name_i or not is_name(r[name_i]) or not (r[0].isdigit()):
            continue
        name = r[name_i]
        note = " · ".join(c for c in r[notes_i:] if c)
        p = {"notes": note or None, "disqualified": any(r[i] == "DISQ" for i in rcols if i < len(r))}
        if round_i is not None and num(r[round_i] or ""):
            p["round"] = num(r[round_i])
        players[name] = p
        subs += subs_from_note(name, note)
        p["_forfeits"] = forfeits_from_note(name, note)
    return players, subs


def forfeits(players: dict) -> list[dict]:
    return [f for p in players.values() for f in p.pop("_forfeits", [])]


def standings_league(stem: str) -> dict:
    """League standings blocks: the notes beside each name, e.g. '(replacing Daniel Squindo)'."""
    players, right = {}, ""
    for r in rows(stem):
        if len(r) > 7 and r[7] and not r[7].isdigit() and r[7] != "#️⃣" and r[7] != "#":
            right = r[7]          # the right-hand block: FINAL, or the provisional play-in (no real notes)
        for name_i, note_i, idx_i in ((2, 6, 0), (9, 13, 7)):
            if idx_i == 7 and not right.upper().startswith("FINAL"):
                continue
            if len(r) > note_i and r[idx_i].isdigit() and is_name(r[name_i]) and r[note_i] \
                    and not re.fullmatch(r"[\d.,]+", r[note_i]):
                players[r[name_i]] = {"notes": r[note_i].strip().removeprefix("(").removesuffix(")").strip()}
    return players


def welcome(stem: str, note_col: int | None = None) -> dict:
    """Registered players (with the license column, if the sheet has one), waiting list and
    previous-season players (with the note in that same column)."""
    out, section = {}, None
    for r in rows(stem):
        head = r[0] if r else ""
        if head in ("PLAYERS", "WAITING LIST", "PREVIOUS SEASON PLAYERS"):
            section = head
            continue
        if head and head.isupper() and len(head) > 3:
            section = None                    # GROUPS STAGE ADVANCE etc.
            continue
        if not section or len(r) < 2 or not is_name(r[1]):
            continue
        extra = (r[note_col] or None) if note_col is not None and len(r) > note_col else None
        if section == "PLAYERS":
            out[r[1]] = {"license": extra} if extra else {}
        elif section == "WAITING LIST":
            out[r[1]] = {"status": "waiting"}
        else:
            out[r[1]] = {"status": "withdrawn", "notes": extra}
    return out


def rules(stem: str) -> str:
    """The Rules tab, one paragraph per row, a blank line before each numbered section."""
    out = []
    for r in rows(stem):
        if r and r[0]:
            if out and re.match(r"^\d+\.\s", r[0]):
                out.append("")
            out.append(r[0])
    return "\n".join(out).strip()


def merge(*dicts: dict) -> dict:
    out: dict = {}
    for d in dicts:
        for name, vals in d.items():
            cur = out.setdefault(name, {})
            for k, v in vals.items():
                if v in (None, ""):
                    continue
                if k == "notes" and cur.get("notes") and v not in cur["notes"]:
                    cur["notes"] = f"{cur['notes']} · {v}"
                else:
                    cur[k] = v
    return out


# Corrections where the sheet's own numbers contradict its notes.
# IHISL S2, Group 3: the note "(replacing Steve Greenwood & David Garcia & Bjorn Kero & Felix Yu)"
# sits on Jeromey Martin's row, but his 1,202 points are his own five games; the slot's record
# (10 + 100 + 1,000 + 0 = 1,110 and 100 VP) is summed on John Riston, who holds it in L042.
FIXES = {
    "IHISL-2": {
        "Jeromey Martin": {"replaces": [], "notes": None},
        "John Riston": {"replaces": ["Steve Greenwood", "David Garcia", "Bjorn Kero", "Felix Yu"]},
    },
}


def with_replaces(players: dict) -> dict:
    """'replacing A & B' in the League notes -> the slot they took over."""
    for name, p in players.items():
        m = re.match(r"replacing (.+)$", p.get("notes") or "", re.I)
        if m:
            p["replaces"] = [x.strip() for x in re.split(r"&|,| and ", m.group(1)) if x.strip()]
            p.pop("notes")                    # the slot itself now says it
    return players


def apply_fixes(key: str, players: dict) -> dict:
    for name, vals in FIXES.get(key, {}).items():
        cur = players.setdefault(name, {})
        for k, v in vals.items():
            if v is None:
                cur.pop(k, None)
            else:
                cur[k] = v
    return players


def build() -> dict:
    cup2_p, cup2_s = standings_rounds("cup_stand2")
    cup1_p, cup1_s = standings_rounds("cup_stand1")
    tr1_p, tr1_s = standings_rounds("tr_stand1")
    lg_w = welcome("lg_welcome", note_col=8)
    lg2_players = apply_fixes("IHISL-2", with_replaces(merge(lg_w, standings_league("lg_stand2"))))
    lg2_subs = [s for n, p in lg2_players.items() for s in subs_from_note(n, p.get("notes") or "")]
    cup1_f, cup2_f, tr1_f = forfeits(cup1_p), forfeits(cup2_p), forfeits(tr1_p)
    return {
        "_source": "scripts/tournaments/build_backfill.py (CSV snapshot of the IHISC, IHISL and IHIST sheets)",
        "IHISC-1": {"format": "cup", "points": SEASON1_POINTS, "games": schedule("cup_sched1"), "players": cup1_p,
                    "subs": cup1_s, "forfeits": cup1_f, "helped": helped(cup1_p)},
        "IHISC-2": {"format": "cup", "games": schedule("cup_sched2"),
                    "players": merge(welcome("cup_welcome"), cup2_p), "subs": cup2_s, "forfeits": cup2_f,
                    "helped": helped(cup2_p), "rules": rules("cup_rules")},
        "IHISL-1": {"format": "league", "points": SEASON1_POINTS, "games": schedule("lg_sched1"),
                    "players": standings_league("lg_stand1"), "subs": []},
        "IHISL-2": {"format": "league", "games": schedule("lg_sched2"), "players": lg2_players, "subs": lg2_subs,
                    "rules": rules("lg_rules")},
        "IHIST-1": {"format": "swiss", "games": schedule("tr_sched1"),
                    "players": merge(welcome("tr_welcome"), tr1_p), "subs": tr1_s, "forfeits": tr1_f,
                    "helped": helped(tr1_p), "rules": rules("tr_rules")},
    }


if __name__ == "__main__":
    if "--download" in sys.argv:
        download()
    data = build()
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for k, v in data.items():
        if k.startswith("_"):
            continue
        print(k, "games", len(v["games"]), "players", len(v["players"]), "subs", len(v["subs"]), "forfeits", len(v.get("forfeits", [])),
              "rules", len(v.get("rules", "")))
