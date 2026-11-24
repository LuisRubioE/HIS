"""tournaments.points and game_substitutions.helped.

points: the points per place of a tournament that did not use the standard
table (League and Cup Season 1: 7, 4, 2, 1, 0, 0). helped: a substitute who
only came in to help finish a table; in a tournament the result does not
count for them.

Idempotent, like 0002 to 0007: production gets these columns from main.py
before Alembic reaches it.

Revision ID: 0008_points_and_helped
Revises: 0007_tournament_planned_tables
Create Date: 2026-11-24
"""
from alembic import op
import sqlalchemy as sa

revision = "0008_points_and_helped"
down_revision = "0007_tournament_planned_tables"
branch_labels = None
depends_on = None


def _has_column(table: str, col: str) -> bool:
    return col in {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    if not _has_column("tournaments", "points"):
        op.add_column("tournaments", sa.Column("points", sa.String(40), nullable=True))
    if not _has_column("game_substitutions", "helped"):
        op.add_column("game_substitutions", sa.Column("helped", sa.Boolean(), nullable=False,
                                                     server_default=sa.false()))


def downgrade() -> None:
    if _has_column("game_substitutions", "helped"):
        op.drop_column("game_substitutions", "helped")
    if _has_column("tournaments", "points"):
        op.drop_column("tournaments", "points")
