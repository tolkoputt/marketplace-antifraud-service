from datetime import datetime
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.application.ports.repositories import (
    AuditRepository,
    DecisionRepository,
)
from src.domain.entities import DecisionRecord
from src.infrastructure.persistence.models import (
    AuditEventModel,
    DecisionModel,
)


class SQLAlchemyDecisionRepository(DecisionRepository):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(
        self,
        ad_id: int,
        content_hash: str,
    ) -> DecisionRecord | None:
        result = await self._session.execute(
            select(DecisionModel).where(
                DecisionModel.ad_id == ad_id,
                DecisionModel.content_hash == content_hash,
            )
        )
        model = result.scalar_one_or_none()
        return _to_entity(model) if model else None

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
        stmt = (
            pg_insert(DecisionModel)
            .values(
                ad_id=ad_id,
                user_id=user_id,
                content_hash=content_hash,
                policy_version=policy_version,
                dataset_version=dataset_version,
                model=model,
                probabilities=probabilities,
                decision=decision,
                reason_categories=reason_categories,
                uncertain_categories=uncertain_categories,
                reason=reason,
                raw_response=raw_response,
                usage=usage,
            )
            .on_conflict_do_nothing(constraint="uq_antifraud_decisions_ad_hash")
        )
        await self._session.execute(stmt)
        await self._session.flush()
        existing = await self.get(ad_id, content_hash)
        assert existing is not None
        return existing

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
        await self._session.execute(
            update(DecisionModel)
            .where(DecisionModel.id == decision_id)
            .values(
                policy_version=policy_version,
                dataset_version=dataset_version,
                model=model,
                probabilities=probabilities,
                decision=decision,
                reason_categories=reason_categories,
                uncertain_categories=uncertain_categories,
                reason=reason,
                raw_response=raw_response,
                usage=usage,
                updated_at=func.now(),
            )
        )
        await self._session.flush()
        model_row = await self._session.get(DecisionModel, decision_id)
        assert model_row is not None
        return _to_entity(model_row)

    async def touch_error(self, decision_id: int, updated_at: datetime) -> None:
        await self._session.execute(
            update(DecisionModel)
            .where(DecisionModel.id == decision_id)
            .values(updated_at=updated_at)
        )

    async def mark_skipped(self, decision_id: int, updated_at: datetime) -> None:
        await self._session.execute(
            update(DecisionModel)
            .where(DecisionModel.id == decision_id)
            .values(decision="skipped", updated_at=updated_at)
        )

    async def mark_applied(
        self,
        decision_id: int,
        applied_at: datetime,
    ) -> None:
        await self._session.execute(
            update(DecisionModel)
            .where(DecisionModel.id == decision_id)
            .values(applied_at=applied_at, updated_at=applied_at)
        )

    async def count_fraud_blocks(self, user_id: int, since: datetime) -> int:
        result = await self._session.execute(
            select(func.count())
            .select_from(DecisionModel)
            .where(
                DecisionModel.user_id == user_id,
                DecisionModel.decision == "block",
                DecisionModel.applied_at.is_not(None),
                DecisionModel.applied_at >= since,
                DecisionModel.reason_categories.contains(["fraud"]),
            )
        )
        return result.scalar_one()

    async def list_retryable_errors(
        self,
        updated_before: datetime,
        limit: int,
    ) -> list[DecisionRecord]:
        result = await self._session.execute(
            select(DecisionModel)
            .where(
                DecisionModel.decision == "error",
                DecisionModel.updated_at <= updated_before,
            )
            .order_by(DecisionModel.updated_at.asc())
            .limit(limit)
        )
        return [_to_entity(m) for m in result.scalars().all()]

    async def list_unapplied_blocks(self, limit: int) -> list[DecisionRecord]:
        result = await self._session.execute(
            select(DecisionModel)
            .where(
                DecisionModel.decision == "block",
                DecisionModel.applied_at.is_(None),
            )
            .order_by(DecisionModel.created_at.asc())
            .limit(limit)
        )
        return [_to_entity(m) for m in result.scalars().all()]

    async def list_for_ad(self, ad_id: int) -> list[DecisionRecord]:
        result = await self._session.execute(
            select(DecisionModel)
            .where(DecisionModel.ad_id == ad_id)
            .order_by(DecisionModel.created_at.desc())
        )
        return [_to_entity(m) for m in result.scalars().all()]


class SQLAlchemyAuditRepository(AuditRepository):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(
        self,
        event_type: str,
        ad_id: int | None,
        user_id: int | None,
        payload: dict[str, Any],
    ) -> None:
        self._session.add(
            AuditEventModel(
                event_type=event_type,
                ad_id=ad_id,
                user_id=user_id,
                payload=payload,
            )
        )


def _to_entity(model: DecisionModel) -> DecisionRecord:
    return DecisionRecord(
        id=model.id,
        ad_id=model.ad_id,
        user_id=model.user_id,
        content_hash=model.content_hash,
        policy_version=model.policy_version,
        dataset_version=model.dataset_version,
        model=model.model,
        probabilities=model.probabilities,
        decision=model.decision,
        reason_categories=model.reason_categories,
        uncertain_categories=model.uncertain_categories,
        reason=model.reason,
        raw_response=model.raw_response,
        usage=model.usage,
        created_at=model.created_at,
        updated_at=model.updated_at,
        applied_at=model.applied_at,
    )
