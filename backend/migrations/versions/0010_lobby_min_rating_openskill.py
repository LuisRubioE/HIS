"""lobby_tables.min_rating moves from the Elo scale to the OpenSkill's.

The rating a table may ask of its players is now the OpenSkill (mu - 3 sigma,
0 for a newcomer, the best around 20), no longer the Elo (around 5000). A
threshold written on the old scale would shut every player out, so any value
above 100 is cleared: the table then asks for no rating. Data only, no schema.

Revision ID: 0010_lobby_min_rating_openskill
Revises: 0009_skill_ratings
Create Date: 2026-12-11
"""
from alembic import op
import sqlalchemy as sa

revision = "0010_lobby_min_rating_openskill"
down_revision = "0009_skill_ratings"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return name in sa.inspect(op.get_bind()).get_table_names()


def upgrade() -> None:
    # Idempotent by nature: a second run finds nothing above 100.
    if _has_table("lobby_tables"):
        op.execute("UPDATE lobby_tables SET min_rating = NULL WHERE min_rating > 100")


def downgrade() -> None:
    # The old thresholds are gone; there is nothing to put back.
    pass
