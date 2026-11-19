"""castle_commands.args: JSON instead of JSONB on PostgreSQL.

JSONB stores the keys of an object in its own order (shortest first), so a
recorded request body came back to the replay with its keys reordered. A route
that depends on that order then did something else on replay than in the game
(TM Spring deployment: the unit classes moved in another order, same counters,
another list). JSON keeps the text as received. Commands recorded before this
already lost their order; they keep the one JSONB gave them.

Idempotent, like 0002 and 0003: a database created from the models already
has the column as JSON; SQLite has no JSONB.

Revision ID: 0004_castle_command_args_json
Revises: 0003_castle_client_events
Create Date: 2026-11-19
"""
from alembic import op
import sqlalchemy as sa

revision = "0004_castle_command_args_json"
down_revision = "0003_castle_client_events"
branch_labels = None
depends_on = None


def _has_args_of_type(udt: str) -> bool:
    """Is castle_commands.args of this PostgreSQL type (json, jsonb)?"""
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return False
    return bind.execute(sa.text(
        "SELECT udt_name FROM information_schema.columns "
        "WHERE table_name = 'castle_commands' AND column_name = 'args'")).scalar() == udt


def upgrade() -> None:
    if _has_args_of_type("jsonb"):
        op.execute("ALTER TABLE castle_commands ALTER COLUMN args TYPE json USING args::text::json")


def downgrade() -> None:
    if _has_args_of_type("json"):
        op.execute("ALTER TABLE castle_commands ALTER COLUMN args TYPE jsonb USING args::jsonb")
