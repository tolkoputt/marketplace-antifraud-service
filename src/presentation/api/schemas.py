from datetime import datetime
from typing import Any

from pydantic import BaseModel

from src.domain.entities import DecisionRecord


class DecisionResponse(BaseModel):
    id: int
    ad_id: int
    user_id: int
    content_hash: str
    policy_version: str
    dataset_version: str
    model: str | None
    probabilities: dict[str, float]
    decision: str
    reason_categories: list[str]
    uncertain_categories: list[str]
    reason: str | None
    usage: dict[str, Any] | None
    applied_at: datetime | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_entity(cls, record: DecisionRecord) -> "DecisionResponse":
        return cls(
            id=record.id,
            ad_id=record.ad_id,
            user_id=record.user_id,
            content_hash=record.content_hash,
            policy_version=record.policy_version,
            dataset_version=record.dataset_version,
            model=record.model,
            probabilities=record.probabilities,
            decision=record.decision,
            reason_categories=record.reason_categories,
            uncertain_categories=record.uncertain_categories,
            reason=record.reason,
            usage=record.usage,
            applied_at=record.applied_at,
            created_at=record.created_at,
            updated_at=record.updated_at,
        )
