from datetime import datetime
from typing import Any

from sqlalchemy import (
    DateTime,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class DecisionModel(Base):
    __tablename__ = "antifraud_decisions"
    __table_args__ = (
        UniqueConstraint(
            "ad_id",
            "content_hash",
            name="uq_antifraud_decisions_ad_hash",
        ),
        Index("ix_antifraud_decisions_ad_id", "ad_id"),
        Index("ix_antifraud_decisions_user_id", "user_id"),
        Index("ix_antifraud_decisions_decision", "decision"),
        Index("ix_antifraud_decisions_applied_at", "applied_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    ad_id: Mapped[int] = mapped_column()
    user_id: Mapped[int] = mapped_column()
    content_hash: Mapped[str] = mapped_column(String(64))
    policy_version: Mapped[str] = mapped_column(String(64))
    dataset_version: Mapped[str] = mapped_column(String(64))
    model: Mapped[str | None] = mapped_column(String(64), nullable=True)
    probabilities: Mapped[dict[str, Any]] = mapped_column(JSONB)
    decision: Mapped[str] = mapped_column(String(32))
    reason_categories: Mapped[list[str]] = mapped_column(JSONB)
    uncertain_categories: Mapped[list[str]] = mapped_column(JSONB)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    raw_response: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    usage: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    applied_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )


class AuditEventModel(Base):
    __tablename__ = "antifraud_audit_events"
    __table_args__ = (
        Index("ix_antifraud_audit_events_ad_id", "ad_id"),
        Index("ix_antifraud_audit_events_user_id", "user_id"),
        Index("ix_antifraud_audit_events_event_type", "event_type"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    event_type: Mapped[str] = mapped_column(String(64))
    ad_id: Mapped[int | None] = mapped_column(nullable=True)
    user_id: Mapped[int | None] = mapped_column(nullable=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
