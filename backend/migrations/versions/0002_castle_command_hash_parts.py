"""castle_commands.hash_parts: a short digest of each part of the state after
the command, so a replay can say which part differs (Phase 1).

Idempotent on purpose: databases created from the models (tests, CI, replay
scratch databases) already have the column when Alembic runs, because
create_all builds the current models first (docs/MIGRATIONS.md).

Revision ID: 0002_castle_command_hash_parts
Revises: 0001_baseline
Create Date: 2026-11-12
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0002_castle_command_hash_parts"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def _has_column(table: str, column: str) -> bool:
    return column in {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    if not _has_column("castle_commands", "hash_parts"):
        op.add_column("castle_commands",
                      sa.Column("hash_parts", sa.JSON().with_variant(JSONB(), "postgresql"), nullable=True))


def downgrade() -> None:
    if _has_column("castle_commands", "hash_parts"):
        with op.batch_alter_table("castle_commands") as batch:
            batch.drop_column("hash_parts")
