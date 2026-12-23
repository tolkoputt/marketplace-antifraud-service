import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from src.application.exceptions import (
    AdServiceUnavailableError,
    AnalysisUnavailableError,
    AuthServiceUnavailableError,
)
from src.application.ports.analyzer import RiskAnalyzer
from src.application.ports.services import AccountGateway, AdGateway
from src.application.ports.uow import UnitOfWork
from src.application.ports.usecases import AdEventHandler
from src.domain.entities import AdDetails, DecisionRecord
from src.domain.hashing import compute_content_hash
from src.domain.policy import Policy
from src.tracing import new_trace_id

logger = logging.getLogger(__name__)


class AntifraudProcessor(AdEventHandler):
    def __init__(
        self,
        uow_factory: Callable[[], UnitOfWork],
        ad_gateway: AdGateway,
        account_gateway: AccountGateway,
        analyzer: RiskAnalyzer,
        policy: Policy,
        *,
        fraud_window_days: int = 7,
        fraud_block_limit: int = 3,
        retry_delay_seconds: int = 300,
        batch_size: int = 20,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._uow_factory = uow_factory
        self._ad_gateway = ad_gateway
        self._account_gateway = account_gateway
        self._analyzer = analyzer
        self._policy = policy
        self._fraud_window_days = fraud_window_days
        self._fraud_block_limit = fraud_block_limit
        self._retry_delay_seconds = retry_delay_seconds
        self._batch_size = batch_size
        self._clock = clock or (lambda: datetime.now(UTC))

    async def handle_event(self, ad_id: int, trace_id: str) -> None:
        ad = await self._ad_gateway.get(ad_id, trace_id)
        if ad is None or ad.status != "active":
            return

        content_hash = compute_content_hash(
            title=ad.title,
            description=ad.description,
            price=ad.price,
            category=ad.category,
            city=ad.city,
        )
        async with self._uow_factory() as uow:
            existing = await uow.decisions.get(ad.ad_id, content_hash)

        if existing is None:
            record = await self._analyze_and_store(ad, content_hash, trace_id)
            if record.decision != "error":
                await self._apply(record, trace_id)
            return

        if existing.decision == "block" and existing.applied_at is None:
            await self._apply(existing, trace_id)
        elif existing.decision == "allow" and existing.applied_at is None:
            await self._mark_allow_applied(existing)

    async def retry_pending(self) -> None:
        now = self._clock()
        async with self._uow_factory() as uow:
            retryable = await uow.decisions.list_retryable_errors(
                now - timedelta(seconds=self._retry_delay_seconds),
                self._batch_size,
            )
        for record in retryable:
            try:
                await self._retry_error(record, new_trace_id())
            except AdServiceUnavailableError:
                logger.warning(
                    "ad service unavailable during retry ad_id=%s", record.ad_id
                )

        async with self._uow_factory() as uow:
            unapplied = await uow.decisions.list_unapplied_blocks(self._batch_size)
        for record in unapplied:
            await self._apply(record, new_trace_id())

    async def _analyze_and_store(
        self,
        ad: AdDetails,
        content_hash: str,
        trace_id: str,
    ) -> DecisionRecord:
        now = self._clock()
        try:
            analysis = await self._analyzer.analyze(ad, trace_id)
            decision = self._policy.evaluate(analysis.probabilities)
        except (AnalysisUnavailableError, ValueError) as exc:
            async with self._uow_factory() as uow:
                record = await uow.decisions.create_if_absent(
                    ad_id=ad.ad_id,
                    user_id=ad.user_id,
                    content_hash=content_hash,
                    policy_version=self._policy.policy_version,
                    dataset_version=self._policy.dataset_version,
                    model=None,
                    probabilities={},
                    decision="error",
                    reason_categories=[],
                    uncertain_categories=[],
                    reason=None,
                    raw_response=None,
                    usage=None,
                )
                await uow.audit.add(
                    "analysis_failed",
                    ad.ad_id,
                    ad.user_id,
                    {
                        "content_hash": content_hash,
                        "error": str(exc),
                        "policy_version": self._policy.policy_version,
                        "dataset_version": self._policy.dataset_version,
                    },
                )
                await uow.commit()
            return record

        async with self._uow_factory() as uow:
            record = await uow.decisions.create_if_absent(
                ad_id=ad.ad_id,
                user_id=ad.user_id,
                content_hash=content_hash,
                policy_version=self._policy.policy_version,
                dataset_version=self._policy.dataset_version,
                model=analysis.model,
                probabilities=analysis.probabilities,
                decision=decision.decision,
                reason_categories=decision.reason_categories,
                uncertain_categories=decision.uncertain_categories,
                reason=decision.reason,
                raw_response=analysis.raw_response,
                usage=analysis.usage,
            )
            await uow.audit.add(
                "decision_made",
                ad.ad_id,
                ad.user_id,
                {
                    "decision_id": record.id,
                    "content_hash": content_hash,
                    "decision": decision.decision,
                    "reason_categories": decision.reason_categories,
                    "uncertain_categories": decision.uncertain_categories,
                    "model": analysis.model,
                    "policy_version": self._policy.policy_version,
                    "dataset_version": self._policy.dataset_version,
                    "at": now.isoformat(),
                },
            )
            await uow.commit()
        return record

    async def _retry_error(self, record: DecisionRecord, trace_id: str) -> None:
        now = self._clock()
        ad = await self._ad_gateway.get(record.ad_id, trace_id)
        if ad is None or ad.status != "active":
            async with self._uow_factory() as uow:
                await uow.decisions.mark_skipped(record.id, now)
                await uow.audit.add(
                    "analysis_skipped",
                    record.ad_id,
                    record.user_id,
                    {"decision_id": record.id, "reason": "ad_not_active"},
                )
                await uow.commit()
            return

        content_hash = compute_content_hash(
            title=ad.title,
            description=ad.description,
            price=ad.price,
            category=ad.category,
            city=ad.city,
        )
        if content_hash != record.content_hash:
            async with self._uow_factory() as uow:
                await uow.decisions.mark_skipped(record.id, now)
                await uow.audit.add(
                    "analysis_skipped",
                    record.ad_id,
                    record.user_id,
                    {"decision_id": record.id, "reason": "content_changed"},
                )
                await uow.commit()
            return

        try:
            analysis = await self._analyzer.analyze(ad, trace_id)
            decision = self._policy.evaluate(analysis.probabilities)
        except (AnalysisUnavailableError, ValueError) as exc:
            async with self._uow_factory() as uow:
                await uow.decisions.touch_error(record.id, now)
                await uow.audit.add(
                    "analysis_failed",
                    record.ad_id,
                    record.user_id,
                    {
                        "decision_id": record.id,
                        "content_hash": record.content_hash,
                        "error": str(exc),
                        "retry": True,
                    },
                )
                await uow.commit()
            return

        async with self._uow_factory() as uow:
            updated = await uow.decisions.replace_error_decision(
                record.id,
                policy_version=self._policy.policy_version,
                dataset_version=self._policy.dataset_version,
                model=analysis.model,
                probabilities=analysis.probabilities,
                decision=decision.decision,
                reason_categories=decision.reason_categories,
                uncertain_categories=decision.uncertain_categories,
                reason=decision.reason,
                raw_response=analysis.raw_response,
                usage=analysis.usage,
            )
            await uow.audit.add(
                "decision_made",
                record.ad_id,
                record.user_id,
                {
                    "decision_id": updated.id,
                    "content_hash": record.content_hash,
                    "decision": decision.decision,
                    "reason_categories": decision.reason_categories,
                    "uncertain_categories": decision.uncertain_categories,
                    "model": analysis.model,
                    "policy_version": self._policy.policy_version,
                    "dataset_version": self._policy.dataset_version,
                    "retry": True,
                },
            )
            await uow.commit()
        await self._apply(updated, trace_id)

    async def _mark_allow_applied(self, record: DecisionRecord) -> None:
        async with self._uow_factory() as uow:
            await uow.decisions.mark_applied(record.id, self._clock())
            await uow.commit()

    async def _apply(self, record: DecisionRecord, trace_id: str) -> None:
        now = self._clock()
        if record.decision == "allow":
            await self._mark_allow_applied(record)
            return
        if record.decision != "block":
            return

        reason = record.reason or "Объявление заблокировано: нарушение правил."
        try:
            blocked = await self._ad_gateway.block(record.ad_id, reason, trace_id)
        except AdServiceUnavailableError as exc:
            await self._audit_apply_failed(
                record,
                "ad_service_unavailable",
                str(exc),
            )
            return

        deleted_account = False
        fraud_blocks = 0
        if blocked is not None and "fraud" in record.reason_categories:
            since = now - timedelta(days=self._fraud_window_days)
            async with self._uow_factory() as uow:
                applied_count = await uow.decisions.count_fraud_blocks(
                    record.user_id,
                    since,
                )
            fraud_blocks = applied_count + (0 if record.applied_at is not None else 1)
            if fraud_blocks >= self._fraud_block_limit:
                try:
                    await self._account_gateway.soft_delete(
                        record.user_id,
                        trace_id,
                    )
                except AuthServiceUnavailableError as exc:
                    await self._audit_apply_failed(
                        record,
                        "auth_service_unavailable",
                        str(exc),
                        extra={"fraud_blocks": fraud_blocks},
                    )
                    return
                deleted_account = True

        async with self._uow_factory() as uow:
            await uow.decisions.mark_applied(record.id, now)
            await uow.audit.add(
                "ad_block_applied",
                record.ad_id,
                record.user_id,
                {
                    "decision_id": record.id,
                    "content_hash": record.content_hash,
                    "reason_categories": record.reason_categories,
                    "reason": reason,
                    "block_applied": blocked is not None,
                    "fraud_blocks": fraud_blocks,
                },
            )
            if deleted_account:
                await uow.audit.add(
                    "account_soft_deleted",
                    record.ad_id,
                    record.user_id,
                    {
                        "decision_id": record.id,
                        "fraud_blocks": fraud_blocks,
                        "window_days": self._fraud_window_days,
                    },
                )
            await uow.commit()

    async def _audit_apply_failed(
        self,
        record: DecisionRecord,
        error_type: str,
        error: str,
        extra: dict | None = None,
    ) -> None:
        payload: dict = {
            "decision_id": record.id,
            "content_hash": record.content_hash,
            "error_type": error_type,
            "error": error,
        }
        if extra:
            payload.update(extra)
        async with self._uow_factory() as uow:
            await uow.audit.add(
                "apply_failed",
                record.ad_id,
                record.user_id,
                payload,
            )
            await uow.commit()
