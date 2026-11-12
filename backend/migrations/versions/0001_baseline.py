"""Baseline: the schema as it stands when Alembic was adopted.

Everything up to this point (every table, including CASTLE Phase 0's
castle_game_rng, castle_commands and castle_snapshots, and the column
castle_games.state_version) is created and evolved by app.main._migrate_schema(),
which keeps running at every start-up, before Alembic. This revision changes
nothing: it only marks the point from which schema changes are Alembic
revisions. On a database with no Alembic history, `upgrade head` runs it and
records it in alembic_version.

Revision ID: 0001_baseline
Revises:
Create Date: 2026-11-12
"""

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
