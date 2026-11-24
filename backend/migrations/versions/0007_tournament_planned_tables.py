"""tournament_planned_tables: the tables of a tournament that are not games yet.

The Play-In and the Final of a League, a Cup's next round: who will sit at
each table as far as it is known (a confirmed player, a few candidates, or
"Group 3 Winner"), shown in the tournament's schedule until the game exists.

Idempotent, like 0002 to 0006: a database created from the models already
has the table.

Revision ID: 0007_tournament_planned_tables
Revises: 0006_audit_log_event_details
Create Date: 2026-11-24
"""
from alembic import op
import sqlalchemy as sa

revision = "0007_tournament_planned_tables"
down_revision = "0006_audit_log_event_details"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    if _has_table("tournament_planned_tables"):
        return
    op.create_table(
        "tournament_planned_tables",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tournament_id", sa.Integer(), sa.ForeignKey("tournaments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("code", sa.String(20), nullable=False),
        sa.Column("stage", sa.String(40), nullable=True),
        sa.Column("game_type", sa.String(10), nullable=True),
        sa.Column("moderator_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("seats", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_tournament_planned_tables_id", "tournament_planned_tables", ["id"])
    op.create_index("ix_tournament_planned_tables_tournament_id", "tournament_planned_tables", ["tournament_id"])


def downgrade() -> None:
    if _has_table("tournament_planned_tables"):
        op.drop_table("tournament_planned_tables")
