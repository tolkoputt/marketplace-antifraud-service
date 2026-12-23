from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class AdDetails:
    ad_id: int
    user_id: int
    title: str
    description: str
    price: int
    category: str
    city: str
    status: str


@dataclass(frozen=True)
class RiskAnalysis:
    probabilities: dict[str, float]
    model: str | None = None
    usage: dict[str, Any] | None = None
    raw_response: dict[str, Any] | None = None


@dataclass(frozen=True)
class PolicyDecision:
    decision: str
    reason_categories: list[str]
    reason: str | None
    uncertain_categories: list[str]


@dataclass
class DecisionRecord:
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
    raw_response: dict[str, Any] | None
    usage: dict[str, Any] | None
    created_at: datetime
    updated_at: datetime
    applied_at: datetime | None = None
