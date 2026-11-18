"""What a database looks like: its schema, row counts and content digests.

Snapshots are plain JSON so they can be stored next to the report and compared:
  schema     tables -> columns (type, nullability, default), indexes, constraints
  counts     table -> exact row count
  digests    table -> [rows, order-independent hash of the given columns]
  per_game   game_id -> table -> [rows, hash] for every table with a game_id
"""
from typing import Dict, Iterable, List, Optional

from common import connect

_HASH = "coalesce(sum(('x' || substr(md5({expr}), 1, 15))::bit(60)::bigint), 0)"


def _q(ident: str) -> str:
    return '"' + ident.replace('"', '""') + '"'


def schema_snapshot(url: str) -> dict:
    conn = connect(url, readonly=True)
    try:
        cur = conn.cursor()
        cur.execute("""SELECT table_name FROM information_schema.tables
                       WHERE table_schema = 'public' AND table_type = 'BASE TABLE' ORDER BY 1""")
        tables = {r[0]: {"columns": {}, "indexes": {}, "constraints": {}} for r in cur.fetchall()}
        cur.execute("""SELECT table_name, column_name, data_type, udt_name, is_nullable, column_default,
                              character_maximum_length
                       FROM information_schema.columns WHERE table_schema = 'public'
                       ORDER BY table_name, ordinal_position""")
        for t, c, dt, udt, nul, default, ln in cur.fetchall():
            if t in tables:
                typ = udt if dt == "USER-DEFINED" else dt
                if ln:
                    typ = f"{typ}({ln})"
                tables[t]["columns"][c] = {"type": typ, "nullable": nul == "YES",
                                           "default": _norm_default(default)}
        cur.execute("SELECT tablename, indexname, indexdef FROM pg_indexes WHERE schemaname = 'public'")
        for t, name, d in cur.fetchall():
            if t in tables:
                tables[t]["indexes"][name] = d
        cur.execute("""SELECT rel.relname, con.conname, pg_get_constraintdef(con.oid)
                       FROM pg_constraint con JOIN pg_class rel ON rel.oid = con.conrelid
                       JOIN pg_namespace n ON n.oid = rel.relnamespace WHERE n.nspname = 'public'""")
        for t, name, d in cur.fetchall():
            if t in tables:
                tables[t]["constraints"][name] = d
        return {"tables": tables}
    finally:
        conn.close()


def _norm_default(d: Optional[str]) -> Optional[str]:
    # nextval('x_id_seq'::regclass) is the same default whatever the sequence is called
    if d and d.startswith("nextval("):
        return "nextval(<seq>)"
    return d


def row_counts(url: str, tables: Iterable[str]) -> Dict[str, int]:
    conn = connect(url, readonly=True)
    try:
        cur = conn.cursor()
        out = {}
        for t in sorted(tables):
            cur.execute(f"SELECT count(*) FROM {_q(t)}")
            out[t] = cur.fetchone()[0]
        return out
    finally:
        conn.close()


def _row_expr(cols: List[str]) -> str:
    # json_build_array keeps NULLs and types apart (NULL vs 'null', 1 vs '1')
    return "json_build_array(" + ", ".join(_q(c) for c in cols) + ")::text"


def table_digests(url: str, table_cols: Dict[str, List[str]]) -> Dict[str, list]:
    """[rows, hash] per table over the given columns (order-independent)."""
    conn = connect(url, readonly=True)
    try:
        cur = conn.cursor()
        out = {}
        for t, cols in sorted(table_cols.items()):
            if not cols:
                continue
            cur.execute(f"SELECT count(*), {_HASH.format(expr=_row_expr(cols))} FROM {_q(t)}")
            n, h = cur.fetchone()
            out[t] = [n, str(h)]
        return out
    finally:
        conn.close()


def per_game_digests(url: str, schema: dict, game_ids: List[int]) -> Dict[str, Dict[str, list]]:
    """For every table with a game_id column (and castle_games itself), the
    rows of each game and their hash. Tells which games a step touched."""
    if not game_ids:
        return {}
    conn = connect(url, readonly=True)
    try:
        cur = conn.cursor()
        out: Dict[str, Dict[str, list]] = {str(g): {} for g in game_ids}
        for t, info in sorted(schema["tables"].items()):
            cols = list(info["columns"])
            key = "id" if t == "castle_games" else "game_id" if "game_id" in cols else None
            if key is None:
                continue
            cur.execute(f"SELECT {_q(key)}, count(*), {_HASH.format(expr=_row_expr(cols))} FROM {_q(t)} "
                        f"WHERE {_q(key)} = ANY(%s) GROUP BY 1", (list(game_ids),))
            for gid, n, h in cur.fetchall():
                out[str(gid)][t] = [n, str(h)]
        return out
    finally:
        conn.close()


def diff_per_game(a: Dict[str, Dict[str, list]], b: Dict[str, Dict[str, list]]) -> Dict[str, List[str]]:
    """{game_id: [tables whose rows for that game differ]}"""
    out = {}
    for gid in sorted(set(a) | set(b), key=int):
        ta, tb = a.get(gid, {}), b.get(gid, {})
        changed = sorted(t for t in set(ta) | set(tb) if ta.get(t) != tb.get(t))
        if changed:
            out[gid] = changed
    return out


def schema_diff(old: dict, new: dict) -> List[dict]:
    """Every difference between two schema snapshots, one entry each:
    {"kind": added|removed|changed, "object": table|column|index|constraint, "name", "old", "new"}."""
    out = []
    to, tn = old["tables"], new["tables"]
    for t in sorted(set(tn) - set(to)):
        out.append({"kind": "added", "object": "table", "name": t, "old": None,
                    "new": ", ".join(tn[t]["columns"])})
    for t in sorted(set(to) - set(tn)):
        out.append({"kind": "removed", "object": "table", "name": t, "old": ", ".join(to[t]["columns"]),
                    "new": None})
    for t in sorted(set(to) & set(tn)):
        for part, obj in (("columns", "column"), ("indexes", "index"), ("constraints", "constraint")):
            a, b = to[t][part], tn[t][part]
            for n in sorted(set(b) - set(a)):
                out.append({"kind": "added", "object": obj, "name": f"{t}.{n}", "old": None, "new": b[n]})
            for n in sorted(set(a) - set(b)):
                out.append({"kind": "removed", "object": obj, "name": f"{t}.{n}", "old": a[n], "new": None})
            for n in sorted(set(a) & set(b)):
                if a[n] != b[n]:
                    out.append({"kind": "changed", "object": obj, "name": f"{t}.{n}", "old": a[n], "new": b[n]})
    return out


def common_columns(a: dict, b: dict) -> Dict[str, List[str]]:
    """Columns of each table present in both snapshots (what a content
    comparison between an old and a new database can look at)."""
    out = {}
    for t in set(a["tables"]) & set(b["tables"]):
        ca, cb = a["tables"][t]["columns"], b["tables"][t]["columns"]
        out[t] = [c for c in ca if c in cb]
    return out
