from dataclasses import replace
from datetime import UTC, datetime
from types import TracebackType
from typing import Any

import pytest

from src.application.ports.analyzer import RiskAnalyzer
from src.application.ports.repositories import AuditRepository, DecisionRepository
from src.application.ports.services import AccountGateway, AdGateway
from src.application.ports.uow import UnitOfWork
from src.domain.entities import AdDetails, DecisionRecord, RiskAnalysis
from src.domain.policy import CATEGORIES, build_policy


class FakeClock:
    def __init__(self, now: datetime | None = None) -> None:
        self.now = now or datetime(2026, 12, 23, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs: Any) -> None:
        from datetime import timedelta

        self.now = self.now + timedelta(**kwargs)


class FakeDecisionRepository(DecisionRepository):
    def __init__(self, clock: FakeClock) -> None:
        self._clock = clock
        self.records: dict[int, DecisionRecord] = {}
        self._next_id = 1

    async def get(self, ad_id: int, content_hash: str) -> DecisionRecord | None:
        for record in self.records.values():
            if record.ad_id == ad_id and record.content_hash == content_hash:
                return record
        return None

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
    ) -> DecisionRecord:
        existing = await self.get(ad_id, content_hash)
        if existing is not None:
            return existing
        now = self._clock()
        record = DecisionRecord(
            id=self._next_id,
            ad_id=ad_id,
            user_id=user_id,
            content_hash=content_hash,
            policy_version=policy_version,
            dataset_version=dataset_version,
            model=model,
            probabilities=dict(probabilities),
            decision=decision,
            reason_categories=list(reason_categories),
            uncertain_categories=list(uncertain_categories),
            reason=reason,
            raw_response=raw_response,
            usage=usage,
            created_at=now,
            updated_at=now,
        )
        self.records[record.id] = record
        self._next_id += 1
        return record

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
    ) -> DecisionRecord:
        record = self.records[decision_id]
        updated = replace(
            record,
            policy_version=policy_version,
            dataset_version=dataset_version,
            model=model,
            probabilities=dict(probabilities),
            decision=decision,
            reason_categories=list(reason_categories),
            uncertain_categories=list(uncertain_categories),
            reason=reason,
            raw_response=raw_response,
            usage=usage,
            updated_at=self._clock(),
        )
        self.records[decision_id] = updated
        return updated

    async def touch_error(self, decision_id: int, updated_at: datetime) -> None:
        record = self.records[decision_id]
        self.records[decision_id] = replace(record, updated_at=updated_at)

    async def mark_skipped(self, decision_id: int, updated_at: datetime) -> None:
        record = self.records[decision_id]
        self.records[decision_id] = replace(
            record,
            decision="skipped",
            updated_at=updated_at,
        )

    async def mark_applied(self, decision_id: int, applied_at: datetime) -> None:
        record = self.records[decision_id]
        self.records[decision_id] = replace(
            record,
            applied_at=applied_at,
            updated_at=applied_at,
        )

    async def count_fraud_blocks(self, user_id: int, since: datetime) -> int:
        return sum(
            1
            for record in self.records.values()
            if record.user_id == user_id
            and record.decision == "block"
            and record.applied_at is not None
            and record.applied_at >= since
            and "fraud" in record.reason_categories
        )

    async def list_retryable_errors(
        self,
        updated_before: datetime,
        limit: int,
    ) -> list[DecisionRecord]:
        items = [
            record
            for record in self.records.values()
            if record.decision == "error" and record.updated_at <= updated_before
        ]
        items.sort(key=lambda r: r.updated_at)
        return items[:limit]

    async def list_unapplied_blocks(self, limit: int) -> list[DecisionRecord]:
        items = [
            record
            for record in self.records.values()
            if record.decision == "block" and record.applied_at is None
        ]
        items.sort(key=lambda r: r.created_at)
        return items[:limit]

    async def list_for_ad(self, ad_id: int) -> list[DecisionRecord]:
        items = [r for r in self.records.values() if r.ad_id == ad_id]
        items.sort(key=lambda r: r.created_at, reverse=True)
        return items


class FakeAuditRepository(AuditRepository):
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    async def add(
        self,
        event_type: str,
        ad_id: int | None,
        user_id: int | None,
        payload: dict[str, Any],
    ) -> None:
        self.events.append(
            {
                "event_type": event_type,
                "ad_id": ad_id,
                "user_id": user_id,
                "payload": payload,
            }
        )


class FakeUnitOfWork(UnitOfWork):
    def __init__(self, clock: FakeClock | None = None) -> None:
        self.clock = clock or FakeClock()
        self.decisions = FakeDecisionRepository(self.clock)
        self.audit = FakeAuditRepository()
        self.committed = 0
        self.rolled_back = 0

    async def commit(self) -> None:
        self.committed += 1

    async def rollback(self) -> None:
        self.rolled_back += 1

    async def __aenter__(self) -> "FakeUnitOfWork":
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        if exc_type is not None:
            await self.rollback()


class FakeAnalyzer(RiskAnalyzer):
    def __init__(self) -> None:
        self.probabilities: dict[str, float] = {
            category: 0.01 for category in CATEGORIES
        }
        self.error: Exception | None = None
        self.calls: list[tuple[AdDetails, str]] = []

    def set_fraud(self, value: float = 0.95) -> None:
        self.probabilities = {category: 0.01 for category in CATEGORIES}
        self.probabilities["fraud"] = value

    def set_spam(self, value: float = 0.9) -> None:
        self.probabilities = {category: 0.01 for category in CATEGORIES}
        self.probabilities["spam"] = value

    async def analyze(self, ad: AdDetails, trace_id: str) -> RiskAnalysis:
        self.calls.append((ad, trace_id))
        if self.error is not None:
            raise self.error
        return RiskAnalysis(
            probabilities=dict(self.probabilities),
            model="jev-test-model",
            usage={"requests_charged": 5, "remaining_requests": 100},
            raw_response={
                "model": "jev-test-model",
                "answers": {
                    category: {"type": "noul", "noul": value}
                    for category, value in self.probabilities.items()
                },
            },
        )


class FakeAdGateway(AdGateway):
    def __init__(self) -> None:
        self.ads: dict[int, AdDetails] = {}
        self.get_calls: list[tuple[int, str]] = []
        self.block_calls: list[tuple[int, str, str]] = []
        self.get_error: Exception | None = None
        self.block_error: Exception | None = None
        self.block_returns_none = False

    async def get(self, ad_id: int, trace_id: str) -> AdDetails | None:
        self.get_calls.append((ad_id, trace_id))
        if self.get_error is not None:
            raise self.get_error
        return self.ads.get(ad_id)

    async def block(
        self,
        ad_id: int,
        reason: str,
        trace_id: str,
    ) -> AdDetails | None:
        self.block_calls.append((ad_id, reason, trace_id))
        if self.block_error is not None:
            raise self.block_error
        if self.block_returns_none:
            return None
        ad = self.ads.get(ad_id)
        if ad is None:
            return None
        blocked = replace(ad, status="blocked")
        self.ads[ad_id] = blocked
        return blocked


class FakeAccountGateway(AccountGateway):
    def __init__(self) -> None:
        self.deleted: list[tuple[int, str]] = []
        self.error: Exception | None = None

    async def soft_delete(self, user_id: int, trace_id: str) -> None:
        if self.error is not None:
            raise self.error
        self.deleted.append((user_id, trace_id))


def make_ad(
    ad_id: int = 1,
    user_id: int = 10,
    title: str = "iPhone 13",
    description: str = "Продаю личный телефон, встреча в центре.",
    price: int = 45000,
    category: str = "Электроника",
    city: str = "Москва",
    status: str = "active",
) -> AdDetails:
    return AdDetails(
        ad_id=ad_id,
        user_id=user_id,
        title=title,
        description=description,
        price=price,
        category=category,
        city=city,
        status=status,
    )


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def fake_uow(clock: FakeClock) -> FakeUnitOfWork:
    return FakeUnitOfWork(clock)


@pytest.fixture
def fake_analyzer() -> FakeAnalyzer:
    return FakeAnalyzer()


@pytest.fixture
def fake_ad_gateway() -> FakeAdGateway:
    return FakeAdGateway()


@pytest.fixture
def fake_account_gateway() -> FakeAccountGateway:
    return FakeAccountGateway()


@pytest.fixture
def policy():
    return build_policy()


@pytest.fixture
def processor(
    fake_uow: FakeUnitOfWork,
    fake_ad_gateway: FakeAdGateway,
    fake_account_gateway: FakeAccountGateway,
    fake_analyzer: FakeAnalyzer,
    policy,
    clock: FakeClock,
):
    from src.application.usecases.process_ad import AntifraudProcessor

    return AntifraudProcessor(
        uow_factory=lambda: fake_uow,
        ad_gateway=fake_ad_gateway,
        account_gateway=fake_account_gateway,
        analyzer=fake_analyzer,
        policy=policy,
        fraud_window_days=7,
        fraud_block_limit=3,
        retry_delay_seconds=300,
        clock=clock,
    )
