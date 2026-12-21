"""castle_waits: how long the table waited for each faction (the moderator's
clocks, castle/waits.py). One new table, nothing else changes. Idempotent like
0002 to 0011: databases built from the models already have it.

Revision ID: 0012_castle_waits
Revises: 0011_castle_undo_steps
Create Date: 2026-12-21
"""
from alembic import op
import sqlalchemy as sa

revision = "0012_castle_waits"
down_revision = "0011_castle_undo_steps"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return name in sa.inspect(op.get_bind()).get_table_names()


def upgrade() -> None:
    if _has_table("castle_waits"):
        return
    big = sa.BigInteger().with_variant(sa.Integer(), "sqlite")
    op.create_table(
        "castle_waits",
        sa.Column("id", big, primary_key=True, autoincrement=True),
        sa.Column("game_id", sa.Integer(), sa.ForeignKey("castle_games.id", ondelete="CASCADE"), nullable=False),
        sa.Column("faction", sa.String(30), nullable=False),
        sa.Column("phase", sa.String(40), nullable=True),
        sa.Column("what", sa.String(200), nullable=True),
        sa.Column("turn", sa.Integer(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("idx_castle_waits_game", "castle_waits", ["game_id", "faction", "started_at"])


def downgrade() -> None:
    if _has_table("castle_waits"):
        op.drop_table("castle_waits")
