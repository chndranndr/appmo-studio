"""Initial APPMO Studio schema (blueprints, generations, feedback_pairs).

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-15
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0001_initial_schema"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "blueprints",
        sa.Column("id", sa.String(length=48), primary_key=True),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("blueprint_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "generations",
        sa.Column("id", sa.String(length=48), primary_key=True),
        sa.Column("blueprint_id", sa.String(length=48), nullable=False),
        sa.Column("parent_generation_id", sa.String(length=48), nullable=True),
        sa.Column("engine_used", sa.String(length=64), nullable=False),
        sa.Column("seed", sa.Integer(), nullable=False),
        sa.Column("ppq", sa.Integer(), nullable=False, server_default="480"),
        sa.Column("total_ticks", sa.Integer(), nullable=False),
        sa.Column("midi_path", sa.Text(), nullable=False),
        sa.Column("scores_json", sa.Text(), nullable=False),
        sa.Column("tracks_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_generations_blueprint_id", "generations", ["blueprint_id"])

    op.create_table(
        "feedback_pairs",
        sa.Column("id", sa.String(length=48), primary_key=True),
        sa.Column("chosen_generation_id", sa.String(length=48), nullable=False),
        sa.Column("rejected_generation_ids_json", sa.Text(), nullable=False),
        sa.Column("blueprint_json", sa.Text(), nullable=False),
        sa.Column("event_type", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_feedback_pairs_chosen_generation_id",
        "feedback_pairs",
        ["chosen_generation_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_feedback_pairs_chosen_generation_id", table_name="feedback_pairs")
    op.drop_table("feedback_pairs")
    op.drop_index("ix_generations_blueprint_id", table_name="generations")
    op.drop_table("generations")
    op.drop_table("blueprints")
