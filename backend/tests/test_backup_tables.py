"""The backup is a full snapshot: every table the app defines is in it, in an
order the restore can insert (parents first) and delete (children first).
A table missing from BACKUP_TABLES is not only left out of the backup: on a
restore its rows are wiped by the cascade from its parent and never put back
(tournament_planned_tables, added without updating the list)."""
from app.database import Base
import app.models  # noqa: F401  (registers the tables)
import app.castle.models  # noqa: F401
from app.routers.admin_import import BACKUP_TABLES, build_backup_dict


def test_every_table_is_backed_up():
    defined = set(Base.metadata.tables)
    assert sorted(defined - set(BACKUP_TABLES)) == [], "add these tables to BACKUP_TABLES"
    assert sorted(set(BACKUP_TABLES) - defined) == [], "BACKUP_TABLES names a table that no longer exists"
    assert len(BACKUP_TABLES) == len(set(BACKUP_TABLES))


def test_parents_come_before_their_children():
    pos = {t: i for i, t in enumerate(BACKUP_TABLES)}
    late = []
    for name, table in Base.metadata.tables.items():
        for fk in table.foreign_keys:
            parent = fk.column.table.name
            if parent != name and pos[parent] > pos[name]:
                late.append((name, parent))
    assert late == [], "each (child, parent) pair: the parent must come first"


def test_the_backup_holds_the_planned_tables(db):
    backup = build_backup_dict(db)
    assert "tournament_planned_tables" in backup["tables"]
    assert "castle_client_events" in backup["tables"]
