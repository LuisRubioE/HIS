"""Alembic (docs/MIGRATIONS.md): one straight line of revisions, applied at
start-up, recorded in alembic_version."""
import pathlib

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text

from app.database import engine

INI = pathlib.Path(__file__).resolve().parents[1] / "alembic.ini"


def _script():
    return ScriptDirectory.from_config(Config(str(INI)))


def test_one_line_of_revisions():
    script = _script()
    assert len(script.get_heads()) == 1, "two revisions share a parent: merge them"
    revs = list(script.walk_revisions())
    assert revs[-1].revision == "0001_baseline" and revs[-1].down_revision is None
    for r in revs:
        assert callable(r.module.upgrade) and callable(r.module.downgrade)


def test_the_app_start_up_brings_the_database_to_head(client):
    with engine.connect() as conn:
        current = conn.execute(text("SELECT version_num FROM alembic_version")).scalars().all()
    assert current == [_script().get_current_head()]


def test_baseline_changes_nothing():
    # The baseline only marks a point: everything before it is main._migrate_schema().
    base = _script().get_revision("0001_baseline")
    src = pathlib.Path(base.path).read_text()
    assert "op." not in src
