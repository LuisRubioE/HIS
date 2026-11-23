"""users.last_seen_at: when each member was last seen on the site.

The admin dashboard said who was "online" from last_login_at, but a session
lasts weeks, so a member who signed in once and keeps using the site looked
absent, and one who signed in an hour ago and left looked present. Every
authenticated request now marks last_seen_at, at most once a minute per
member (app/auth.py), and "online now" means seen in the last 5 minutes.

Idempotent, like 0002 to 0004: a database created from the models already has
the column.

Revision ID: 0005_users_last_seen_at
Revises: 0004_castle_command_args_json
Create Date: 2026-11-21
"""
from alembic import op
import sqlalchemy as sa

revision = "0005_users_last_seen_at"
down_revision = "0004_castle_command_args_json"
branch_labels = None
depends_on = None


def _has_column() -> bool:
    insp = sa.inspect(op.get_bind())
    return any(c["name"] == "last_seen_at" for c in insp.get_columns("users"))


def upgrade() -> None:
    if not _has_column():
        with op.batch_alter_table("users") as b:
            b.add_column(sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    if _has_column():
        with op.batch_alter_table("users") as b:
            b.drop_column("last_seen_at")
