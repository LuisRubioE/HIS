"""TM-062 Witchcraft is a 4 CP card, as printed (the owner, 21 Dec 2026); the
catalogue said 2. Only that value changes, and only while it is still the old
one, so a later edit in the Card Manifest is kept. Card texts stay out of the
repository: they are edited in the Card Manifest.

Revision ID: 0013_tm_witchcraft_cp
Revises: 0012_castle_waits
Create Date: 2026-12-21
"""
from alembic import op
import sqlalchemy as sa

revision = "0013_tm_witchcraft_cp"
down_revision = "0012_castle_waits"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return name in sa.inspect(op.get_bind()).get_table_names()


def upgrade() -> None:
    # idempotent: the WHERE clause changes nothing the second time
    if not _has_table("castle_cards"):
        return
    op.execute(sa.text("UPDATE castle_cards SET ops_value = 4 "
                       "WHERE game_type_code = 'tm' AND card_natural_id = 'TM-062' AND ops_value = 2"))


def downgrade() -> None:
    op.execute(sa.text("UPDATE castle_cards SET ops_value = 2 "
                       "WHERE game_type_code = 'tm' AND card_natural_id = 'TM-062' AND ops_value = 4"))
