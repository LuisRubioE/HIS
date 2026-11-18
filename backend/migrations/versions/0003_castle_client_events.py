"""castle_client_events: browser errors, failed saves and tripped guards that
would otherwise go unseen (castle/client_events.py).

Idempotent on purpose, like 0002: databases created from the models already
have the table when Alembic runs (docs/MIGRATIONS.md).

Revision ID: 0003_castle_client_events
Revises: 0002_castle_command_hash_parts
Create Date: 2026-11-18
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0003_castle_client_events"
down_revision = "0002_castle_command_hash_parts"
branch_labels = None
depends_on = None

TABLE = "castle_client_events"


def _has_table() -> bool:
    return TABLE in sa.inspect(op.get_bind()).get_table_names()


def upgrade() -> None:
    if _has_table():
        return
    big = sa.BigInteger().with_variant(sa.Integer(), "sqlite")
    op.create_table(
        TABLE,
        sa.Column("id", big, primary_key=True, autoincrement=True),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("game_id", sa.Integer(), nullable=True),
        sa.Column("client_version", sa.String(20), nullable=True),
        sa.Column("detail", sa.JSON().with_variant(JSONB(), "postgresql"), nullable=True),
        sa.Column("count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("first_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("last_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("idx_castle_client_events_game", TABLE, ["game_id", "last_at"])
    op.create_index("idx_castle_client_events_last", TABLE, ["last_at"])


def downgrade() -> None:
    if _has_table():
        op.drop_table(TABLE)
