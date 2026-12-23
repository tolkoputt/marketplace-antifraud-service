from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any

from src.domain.entities import DecisionRecord


class DecisionRepository(ABC):
    @abstractmethod
    async def get(self, ad_id: int, content_hash: str) -> DecisionRecord | None: ...

    @abstractmethod
    async def create_if_absent(
        self,
        *,
        ad_id: int,
        user_id: int,
        content_hash: str,
        policy_version: str,
        dataset_version: str,
        model: str | None,
        probabilities: dict[str, float],
        decision: str,
        reason_categories: list[str],
        uncertain_categories: list[str],
        reason: str | None,
        raw_response: dict[str, Any] | None,
        usage: dict[str, Any] | None,
    ) -> DecisionRecord: ...

    @abstractmethod
    async def replace_error_decision(
        self,
        decision_id: int,
        *,
        policy_version: str,
        dataset_version: str,
        model: str | None,
        probabilities: dict[str, float],
        decision: str,
        reason_categories: list[str],
        uncertain_categories: list[str],
        reason: str | None,
        raw_response: dict[str, Any] | None,
        usage: dict[str, Any] | None,
    ) -> DecisionRecord: ...

    @abstractmethod
    async def touch_error(self, decision_id: int, updated_at: datetime) -> None: ...

    @abstractmethod
    async def mark_skipped(self, decision_id: int, updated_at: datetime) -> None: ...

    @abstractmethod
    async def mark_applied(
        self,
        decision_id: int,
        applied_at: datetime,
    ) -> None: ...

    @abstractmethod
    async def count_fraud_blocks(self, user_id: int, since: datetime) -> int: ...

    @abstractmethod
    async def list_retryable_errors(
        self,
        updated_before: datetime,
        limit: int,
    ) -> list[DecisionRecord]: ...

    @abstractmethod
    async def list_unapplied_blocks(self, limit: int) -> list[DecisionRecord]: ...

    @abstractmethod
    async def list_for_ad(self, ad_id: int) -> list[DecisionRecord]: ...


class AuditRepository(ABC):
    @abstractmethod
    async def add(
        self,
        event_type: str,
        ad_id: int | None,
        user_id: int | None,
        payload: dict[str, Any],
    ) -> None: ...
