"""The IE journal's levels (frontend ie-journal.js): every journal line the backend writes for
IE (action types "ie_*") has its level in the page's table, and the Summary shows a line for
every action of IE-2 to IE-8 (builds, influence, moves, pacifications, passages, the End
Phase's steps and choices, VP scored), as TM's Key level shows what was done.

The backend is read with the ast module: the string given to a journal writer (log, _log,
DB.log, IESEQ.log), or to the name a router passes to one ("what"); the two names made at run
time (build.py "ie_<kind>", end_db.py "ie_end_<step>") are expanded from their modules."""
import ast
import pathlib
import re

from app.castle.games.ie import build as BUILD

ROOT = pathlib.Path(__file__).resolve().parents[2]
APP = ROOT / "backend" / "app"
JOURNAL = ROOT / "frontend" / "castle" / "static" / "js" / "ie-journal.js"

LOGGERS = {"log", "_log"}

# what the Summary must show: one line per action of IE-2 to IE-8
SUMMARY = {
    "ie_recruit", "ie_fleet", "ie_fort", "ie_ef",                               # IE-2a
    "ie_influence",                                                              # IE-2b
    "ie_move", "ie_pacify", "ie_passage",                                        # IE-4
    "ie_end_build", "ie_end_port", "ie_end_excess", "ie_end_independence",       # IE-6
    "ie_end_india", "ie_end_stability", "ie_end_choice", "ie_end_metternich", "ie_prep_zouaves", "ie_event",
    "ie_vp_scored", "ie_vp_applied",                                             # IE-8
    "ie_seq_cp_spent", "ie_seq_impulse_end", "ie_seq_phase", "ie_seq_action_over",
}


def _end_steps():
    tree = ast.parse((APP / "castle" / "games" / "ie" / "end_steps.py").read_text())
    return {n.args[0].value for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
            and n.func.attr == "step" and n.args and isinstance(n.args[0], ast.Constant)}


def _fname(f):
    return f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else None


def written():
    """{action type: file} for every IE journal line the backend writes."""
    out, unknown = {}, []
    for py in APP.rglob("*.py"):
        tree = ast.parse(py.read_text())
        for n in ast.walk(tree):
            strs = []
            if isinstance(n, ast.Call) and _fname(n.func) in LOGGERS:
                strs = [a for a in n.args]
            elif isinstance(n, ast.Assign) and isinstance(n.value, ast.Tuple) and n.targets \
                    and isinstance(n.targets[0], ast.Tuple) and n.targets[0].elts \
                    and isinstance(n.targets[0].elts[0], ast.Name) and n.targets[0].elts[0].id == "what":
                strs = n.value.elts[:1]
            for a in strs:
                if isinstance(a, ast.Constant) and isinstance(a.value, str) and a.value.startswith("ie_"):
                    out[a.value] = py.name
                elif isinstance(a, ast.JoinedStr) and a.values and isinstance(a.values[0], ast.Constant) \
                        and str(a.values[0].value).startswith("ie_"):
                    head = a.values[0].value
                    if head == "ie_end_" and py.name == "end_db.py":
                        out.update({f"ie_end_{k}": py.name for k in _end_steps()})
                    elif head == "ie_" and py.name == "build.py":
                        out.update({f"ie_{k}": py.name for k in BUILD.KINDS})
                    else:
                        unknown.append(f"{py.name}: f\"{head}...\"")
    return out, unknown


def levels():
    js = JOURNAL.read_text()
    by = {}
    for lvl in ("KEY", "NORMAL", "ALL"):
        m = re.search(r"\[" + lvl + r"\]:\s*\[(.*?)\n  \]", js, re.S)
        assert m, f"ie-journal.js: no [{lvl}] list"
        body = re.sub(r"//[^\n]*", "", m.group(1))
        by[lvl] = set(re.findall(r"'([a-z0-9_]+)'", body))
    return by


def test_the_backend_is_read():
    w, unknown = written()
    assert not unknown, f"a journal line named at run time: expand it here ({unknown})"
    # the readers find what is known to be written
    assert {"ie_recruit", "ie_ef", "ie_end_india", "ie_passage", "ie_seq_cp_spent", "ie_naval_done"} <= set(w)


def test_every_ie_line_has_its_level():
    w, _ = written()
    lv = levels()
    listed = lv["KEY"] | lv["NORMAL"] | lv["ALL"]
    missing = sorted(t for t in w if t not in listed)
    assert not missing, f"IE journal lines with no level in ie-journal.js (add them to KEY, NORMAL or ALL): {missing}"
    both = (lv["KEY"] & lv["NORMAL"]) | (lv["KEY"] & lv["ALL"]) | (lv["NORMAL"] & lv["ALL"])
    assert not both, f"listed at two levels: {sorted(both)}"


def test_the_summary_shows_every_action():
    w, _ = written()
    lv = levels()
    assert SUMMARY <= set(w), sorted(SUMMARY - set(w))
    assert not SUMMARY - lv["KEY"], f"not in the Summary: {sorted(SUMMARY - lv['KEY'])}"
