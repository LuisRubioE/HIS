"""castle_request_answers: the writes already done and what they answered, for a request the
browser sends twice (castle/once.py). One new table, nothing else changes. Idempotent like 0012:
databases built from the models already have it.

Revision ID: 0016_castle_request_answers
Revises: 0015_castle_player_prefs
Create Date: 2026-12-28
"""
from alembic import op
import sqlalchemy as sa

revision = "0016_castle_request_answers"
down_revision = "0015_castle_player_prefs"
branch_labels = None
depends_on = None

TABLE = "castle_request_answers"


def _has_table(name: str) -> bool:
    return name in sa.inspect(op.get_bind()).get_table_names()


def upgrade() -> None:
    if _has_table(TABLE):
        return
    big = sa.BigInteger().with_variant(sa.Integer(), "sqlite")
    op.create_table(
        TABLE,
        sa.Column("id", big, primary_key=True, autoincrement=True),
        sa.Column("game_id", sa.Integer(), sa.ForeignKey("castle_games.id", ondelete="CASCADE"), nullable=False),
        sa.Column("request_key", sa.String(64), nullable=False),
        sa.Column("status", sa.Integer(), nullable=True),
        sa.Column("content_type", sa.String(100), nullable=True),
        sa.Column("body", sa.LargeBinary(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("game_id", "request_key", name="uq_castle_request_answers"),
    )


def downgrade() -> None:
    if _has_table(TABLE):
        op.drop_table(TABLE)
