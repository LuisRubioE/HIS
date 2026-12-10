"""skill_ratings and skill_game_changes: the OpenSkill rating (app/skill.py).

Two new tables, nothing else changes. Idempotent like 0002 to 0008: databases
built from the models (tests, CI) already have them when Alembic runs.

Revision ID: 0009_skill_ratings
Revises: 0008_points_and_helped
Create Date: 2026-12-10
"""
from alembic import op
import sqlalchemy as sa

revision = "0009_skill_ratings"
down_revision = "0008_points_and_helped"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return name in sa.inspect(op.get_bind()).get_table_names()


def upgrade() -> None:
    if not _has_table("skill_ratings"):
        op.create_table(
            "skill_ratings",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("game_type", sa.String(10), nullable=False),
            sa.Column("mu", sa.Float(), nullable=False),
            sa.Column("sigma", sa.Float(), nullable=False),
            sa.Column("games", sa.Integer(), nullable=False, server_default="0"),
            sa.UniqueConstraint("user_id", "game_type", name="uq_skill_rating_user_game"),
        )
        op.create_index("ix_skill_ratings_user_id", "skill_ratings", ["user_id"])
    if not _has_table("skill_game_changes"):
        op.create_table(
            "skill_game_changes",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("game_player_id", sa.Integer(),
                      sa.ForeignKey("game_players.id", ondelete="CASCADE"), nullable=False, unique=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("before", sa.Float(), nullable=False),
            sa.Column("after", sa.Float(), nullable=False),
        )
        op.create_index("ix_skill_game_changes_user_id", "skill_game_changes", ["user_id"])


def downgrade() -> None:
    if _has_table("skill_game_changes"):
        op.drop_table("skill_game_changes")
    if _has_table("skill_ratings"):
        op.drop_table("skill_ratings")
