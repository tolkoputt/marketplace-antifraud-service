"""create antifraud tables

Revision ID: 0001
Revises:
Create Date: 2026-12-23

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "antifraud_decisions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("ad_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("policy_version", sa.String(length=64), nullable=False),
        sa.Column("dataset_version", sa.String(length=64), nullable=False),
        sa.Column("model", sa.String(length=64), nullable=True),
        sa.Column("probabilities", postgresql.JSONB(), nullable=False),
        sa.Column("decision", sa.String(length=32), nullable=False),
        sa.Column("reason_categories", postgresql.JSONB(), nullable=False),
        sa.Column("uncertain_categories", postgresql.JSONB(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("raw_response", postgresql.JSONB(), nullable=True),
        sa.Column("usage", postgresql.JSONB(), nullable=True),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "ad_id",
            "content_hash",
            name="uq_antifraud_decisions_ad_hash",
        ),
    )
    op.create_index(
        "ix_antifraud_decisions_ad_id",
        "antifraud_decisions",
        ["ad_id"],
    )
    op.create_index(
        "ix_antifraud_decisions_user_id",
        "antifraud_decisions",
        ["user_id"],
    )
    op.create_index(
        "ix_antifraud_decisions_decision",
        "antifraud_decisions",
        ["decision"],
    )
    op.create_index(
        "ix_antifraud_decisions_applied_at",
        "antifraud_decisions",
        ["applied_at"],
    )

    op.create_table(
        "antifraud_audit_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("ad_id", sa.Integer(), nullable=True),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "ix_antifraud_audit_events_ad_id",
        "antifraud_audit_events",
        ["ad_id"],
    )
    op.create_index(
        "ix_antifraud_audit_events_user_id",
        "antifraud_audit_events",
        ["user_id"],
    )
    op.create_index(
        "ix_antifraud_audit_events_event_type",
        "antifraud_audit_events",
        ["event_type"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_antifraud_audit_events_event_type",
        table_name="antifraud_audit_events",
    )
    op.drop_index(
        "ix_antifraud_audit_events_user_id",
        table_name="antifraud_audit_events",
    )
    op.drop_index(
        "ix_antifraud_audit_events_ad_id",
        table_name="antifraud_audit_events",
    )
    op.drop_table("antifraud_audit_events")
    op.drop_index(
        "ix_antifraud_decisions_applied_at",
        table_name="antifraud_decisions",
    )
    op.drop_index(
        "ix_antifraud_decisions_decision",
        table_name="antifraud_decisions",
    )
    op.drop_index(
        "ix_antifraud_decisions_user_id",
        table_name="antifraud_decisions",
    )
    op.drop_index(
        "ix_antifraud_decisions_ad_id",
        table_name="antifraud_decisions",
    )
    op.drop_table("antifraud_decisions")
