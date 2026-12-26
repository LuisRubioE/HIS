"""castle_player_prefs (what each player keeps for a game: notifications, reminders, away
until, private notes: castle/prefs.py) and the reminders already sent of a wait
(castle_waits.reminders, reminded_at: castle/reminders.py).

Idempotent, like 0012: a database created from the models already has them.

Revision ID: 0015_castle_player_prefs
Revises: 0014_users_lang_pref
Create Date: 2026-12-26
"""
from alembic import op
import sqlalchemy as sa

revision = "0015_castle_player_prefs"
down_revision = "0014_users_lang_pref"
branch_labels = None
depends_on = None

TABLE = "castle_player_prefs"
WAITS = (("reminders", sa.Integer()), ("reminded_at", sa.DateTime(timezone=True)))


def _has_table(name: str) -> bool:
    return name in sa.inspect(op.get_bind()).get_table_names()


def _columns(table: str) -> set:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    if not _has_table(TABLE):
        op.create_table(
            TABLE,
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("game_id", sa.Integer(), sa.ForeignKey("castle_games.id", ondelete="CASCADE"), nullable=False),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("notify", sa.String(8), nullable=True),
            sa.Column("remind_hours", sa.Integer(), nullable=True),
            sa.Column("email", sa.Boolean(), nullable=True),
            sa.Column("away_until", sa.Date(), nullable=True),
            sa.Column("note", sa.Text(), nullable=True),
            sa.UniqueConstraint("game_id", "user_id", name="uq_castle_player_prefs"),
        )
    if _has_table("castle_waits"):
        have = _columns("castle_waits")
        for name, kind in WAITS:
            if name not in have:
                with op.batch_alter_table("castle_waits") as b:
                    b.add_column(sa.Column(name, kind, nullable=True))


def downgrade() -> None:
    if _has_table(TABLE):
        op.drop_table(TABLE)
    if _has_table("castle_waits"):
        have = _columns("castle_waits")
        for name, _kind in WAITS:
            if name in have:
                with op.batch_alter_table("castle_waits") as b:
                    b.drop_column(name)
