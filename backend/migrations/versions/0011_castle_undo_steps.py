"""castle_undo_steps: the recipe that undoes each recorded command (the moderator's
undo, docs/CASTLE_DESHACER_DISENO.md). One new table, nothing else changes.
Idempotent like 0002 to 0009: databases built from the models (tests, CI, and
every start through create_all) already have it when Alembic runs.

Revision ID: 0011_castle_undo_steps
Revises: 0010_lobby_min_rating_openskill
Create Date: 2026-12-20
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0011_castle_undo_steps"
down_revision = "0010_lobby_min_rating_openskill"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return name in sa.inspect(op.get_bind()).get_table_names()


def upgrade() -> None:
    if _has_table("castle_undo_steps"):
        return
    big = sa.BigInteger().with_variant(sa.Integer(), "sqlite")
    js = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
    op.create_table(
        "castle_undo_steps",
        sa.Column("id", big, primary_key=True, autoincrement=True),
        sa.Column("game_id", sa.Integer(), sa.ForeignKey("castle_games.id", ondelete="CASCADE"), nullable=False),
        sa.Column("command_seq", sa.Integer(), nullable=False),
        sa.Column("inverse", js, nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("idx_castle_undo_steps_game", "castle_undo_steps", ["game_id", "command_seq"], unique=True)


def downgrade() -> None:
    if _has_table("castle_undo_steps"):
        op.drop_table("castle_undo_steps")
