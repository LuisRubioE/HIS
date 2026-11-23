"""audit_logs.event and audit_logs.details: a typed log.

The log was one sentence per entry. The admin's log now shows each entry by
its type (registration requested, approved, rejected, role changed, profile
edited, suspended, password set...), with an icon, the account it concerns
and what changed (a field, before and after). `event` names the type; the
entries before it, and those about games, tournaments and the rest, keep
event NULL and are shown by what they are about (entity_type). `details`
holds the rest as JSON: {field, from, to}, a rejection's reason, a
registration as sent.

Idempotent, like 0002 to 0005: a database created from the models already
has the columns.

Revision ID: 0006_audit_log_event_details
Revises: 0005_users_last_seen_at
Create Date: 2026-11-21
"""
from alembic import op
import sqlalchemy as sa

revision = "0006_audit_log_event_details"
down_revision = "0005_users_last_seen_at"
branch_labels = None
depends_on = None


def _has_column(name: str) -> bool:
    return any(c["name"] == name for c in sa.inspect(op.get_bind()).get_columns("audit_logs"))


def _has_index(name: str) -> bool:
    return any(i["name"] == name for i in sa.inspect(op.get_bind()).get_indexes("audit_logs"))


def upgrade() -> None:
    need = [c for c in ("event", "details") if not _has_column(c)]
    if need:
        with op.batch_alter_table("audit_logs") as b:
            if "event" in need:
                b.add_column(sa.Column("event", sa.String(40), nullable=True))
            if "details" in need:
                b.add_column(sa.Column("details", sa.JSON(), nullable=True))
    if not _has_index("ix_audit_logs_entity"):
        op.create_index("ix_audit_logs_entity", "audit_logs", ["entity_type", "entity_id"])


def downgrade() -> None:
    if _has_index("ix_audit_logs_entity"):
        op.drop_index("ix_audit_logs_entity", table_name="audit_logs")
    gone = [c for c in ("details", "event") if _has_column(c)]
    if gone:
        with op.batch_alter_table("audit_logs") as b:
            for c in gone:
                b.drop_column(c)
