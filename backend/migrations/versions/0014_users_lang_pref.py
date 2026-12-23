"""users.lang_pref: the language of the pages, the notifications and the emails.

"en", "es" or "zh"; empty: the member never chose (English), so a choice made in
the browser before signing in is not undone by the account. The registration
request carries it too, for the welcome email and the new account.

Idempotent, like 0005: a database created from the models already has them.

Revision ID: 0014_users_lang_pref
Revises: 0013_tm_witchcraft_cp
Create Date: 2026-12-23
"""
from alembic import op
import sqlalchemy as sa

revision = "0014_users_lang_pref"
down_revision = "0013_tm_witchcraft_cp"
branch_labels = None
depends_on = None

TABLES = ("users", "pending_registrations")


def _has_column(table: str) -> bool:
    return any(c["name"] == "lang_pref" for c in sa.inspect(op.get_bind()).get_columns(table))


def upgrade() -> None:
    for t in TABLES:
        if not _has_column(t):
            with op.batch_alter_table(t) as b:
                b.add_column(sa.Column("lang_pref", sa.String(8), nullable=True))


def downgrade() -> None:
    for t in TABLES:
        if _has_column(t):
            with op.batch_alter_table(t) as b:
                b.drop_column("lang_pref")
