import pytest

from src.application.exceptions import (
    AdServiceUnavailableError,
    AnalysisUnavailableError,
    AuthServiceUnavailableError,
)
from tests.conftest import make_ad


@pytest.mark.asyncio
async def test_allow_creates_applied_decision_without_blocking(
    processor,
    fake_uow,
    fake_ad_gateway,
    fake_analyzer,
    fake_account_gateway,
) -> None:
    ad = make_ad(ad_id=1)
    fake_ad_gateway.ads[1] = ad

    await processor.handle_event(1, "trace-1")

    records = list(fake_uow.decisions.records.values())
    assert len(records) == 1
    record = records[0]
    assert record.decision == "allow"
    assert record.applied_at is not None
    assert record.policy_version == "policy-a-five-noul-ru-v1"
    assert record.dataset_version == "jev-antifraud-dataset-v1"
    assert record.model == "jev-test-model"
    assert record.raw_response is not None
    assert fake_ad_gateway.block_calls == []
    assert fake_account_gateway.deleted == []
    assert len(fake_analyzer.calls) == 1
    assert fake_analyzer.calls[0][1] == "trace-1"


@pytest.mark.asyncio
async def test_block_calls_ad_with_deterministic_reason(
    processor,
    fake_uow,
    fake_ad_gateway,
    fake_analyzer,
    fake_account_gateway,
) -> None:
    fake_ad_gateway.ads[1] = make_ad(ad_id=1)
    fake_analyzer.set_fraud(0.95)

    await processor.handle_event(1, "trace-2")

    record = next(iter(fake_uow.decisions.records.values()))
    assert record.decision == "block"
    assert record.reason == (
        "Объявление заблокировано: обнаружены признаки мошенничества."
    )
    assert record.applied_at is not None
    assert fake_ad_gateway.block_calls == [
        (1, record.reason, "trace-2"),
    ]
    assert fake_account_gateway.deleted == []
    events = [e["event_type"] for e in fake_uow.audit.events]
    assert "decision_made" in events
    assert "ad_block_applied" in events


@pytest.mark.asyncio
async def test_repeated_event_does_not_repeat_jev_or_block(
    processor,
    fake_ad_gateway,
    fake_analyzer,
    fake_uow,
) -> None:
    fake_ad_gateway.ads[1] = make_ad(ad_id=1)
    fake_analyzer.set_spam(0.95)

    await processor.handle_event(1, "trace-1")
    await processor.handle_event(1, "trace-2")

    assert len(fake_analyzer.calls) == 1
    assert len(fake_ad_gateway.block_calls) == 1
    assert len(fake_uow.decisions.records) == 1


@pytest.mark.asyncio
async def test_edited_content_triggers_new_analysis(
    processor,
    fake_ad_gateway,
    fake_analyzer,
    fake_uow,
) -> None:
    ad = make_ad(ad_id=1)
    fake_ad_gateway.ads[1] = ad
    await processor.handle_event(1, "trace-1")

    fake_ad_gateway.ads[1] = make_ad(ad_id=1, title="iPhone 13 дешево")
    await processor.handle_event(1, "trace-2")

    assert len(fake_analyzer.calls) == 2
    assert len(fake_uow.decisions.records) == 2


@pytest.mark.asyncio
async def test_inactive_ad_is_skipped(
    processor,
    fake_ad_gateway,
    fake_analyzer,
) -> None:
    fake_ad_gateway.ads[1] = make_ad(ad_id=1, status="archived")

    await processor.handle_event(1, "trace-1")

    assert fake_analyzer.calls == []


@pytest.mark.asyncio
async def test_jev_failure_does_not_block_and_retry_succeeds(
    processor,
    fake_uow,
    fake_ad_gateway,
    fake_analyzer,
    clock,
) -> None:
    fake_ad_gateway.ads[1] = make_ad(ad_id=1)
    fake_analyzer.error = AnalysisUnavailableError("timeout")

    await processor.handle_event(1, "trace-1")

    record = next(iter(fake_uow.decisions.records.values()))
    assert record.decision == "error"
    assert record.applied_at is None
    assert fake_ad_gateway.block_calls == []
    assert any(e["event_type"] == "analysis_failed" for e in fake_uow.audit.events)

    await processor.retry_pending()
    assert len(fake_analyzer.calls) == 1

    clock.advance(seconds=301)
    fake_analyzer.error = None
    fake_analyzer.set_fraud(0.95)
    await processor.retry_pending()

    assert len(fake_analyzer.calls) == 2
    updated = fake_uow.decisions.records[record.id]
    assert updated.decision == "block"
    assert updated.applied_at is not None
    assert len(fake_ad_gateway.block_calls) == 1


@pytest.mark.asyncio
async def test_ad_failure_leaves_unapplied_block_and_retry_applies(
    processor,
    fake_uow,
    fake_ad_gateway,
    fake_analyzer,
) -> None:
    fake_ad_gateway.ads[1] = make_ad(ad_id=1)
    fake_analyzer.set_spam(0.95)
    fake_ad_gateway.block_error = AdServiceUnavailableError("ad down")

    await processor.handle_event(1, "trace-1")

    record = next(iter(fake_uow.decisions.records.values()))
    assert record.decision == "block"
    assert record.applied_at is None
    assert any(e["event_type"] == "apply_failed" for e in fake_uow.audit.events)

    fake_ad_gateway.block_error = None
    await processor.retry_pending()

    assert fake_uow.decisions.records[record.id].applied_at is not None
    assert len(fake_ad_gateway.block_calls) == 2
    assert len(fake_analyzer.calls) == 1


@pytest.mark.asyncio
async def test_three_fraud_blocks_soft_delete_account(
    processor,
    fake_uow,
    fake_ad_gateway,
    fake_analyzer,
    fake_account_gateway,
) -> None:
    for ad_id in (1, 2, 3):
        fake_ad_gateway.ads[ad_id] = make_ad(
            ad_id=ad_id,
            user_id=42,
            title=f"Fraud {ad_id}",
        )
    fake_analyzer.set_fraud(0.95)

    await processor.handle_event(1, "trace-1")
    await processor.handle_event(2, "trace-2")
    assert fake_account_gateway.deleted == []

    await processor.handle_event(3, "trace-3")

    assert fake_account_gateway.deleted == [(42, "trace-3")]
    events = [
        e for e in fake_uow.audit.events if e["event_type"] == "account_soft_deleted"
    ]
    assert len(events) == 1
    assert events[0]["payload"]["fraud_blocks"] == 3
    assert events[0]["payload"]["window_days"] == 7


@pytest.mark.asyncio
async def test_non_fraud_blocks_do_not_delete_account(
    processor,
    fake_ad_gateway,
    fake_analyzer,
    fake_account_gateway,
) -> None:
    for ad_id in (1, 2, 3):
        fake_ad_gateway.ads[ad_id] = make_ad(
            ad_id=ad_id,
            user_id=42,
            title=f"Spam {ad_id}",
        )
    fake_analyzer.set_spam(0.95)

    for ad_id in (1, 2, 3):
        await processor.handle_event(ad_id, f"trace-{ad_id}")

    assert fake_account_gateway.deleted == []


@pytest.mark.asyncio
async def test_fraud_blocks_older_than_week_do_not_count(
    processor,
    fake_ad_gateway,
    fake_analyzer,
    fake_account_gateway,
    clock,
) -> None:
    fake_analyzer.set_fraud(0.95)
    for ad_id in (1, 2):
        fake_ad_gateway.ads[ad_id] = make_ad(
            ad_id=ad_id,
            user_id=42,
            title=f"Fraud {ad_id}",
        )
        await processor.handle_event(ad_id, f"trace-{ad_id}")

    clock.advance(days=8)
    fake_ad_gateway.ads[3] = make_ad(ad_id=3, user_id=42, title="Fraud 3")
    await processor.handle_event(3, "trace-3")

    assert fake_account_gateway.deleted == []


@pytest.mark.asyncio
async def test_auth_failure_keeps_block_unapplied_for_retry(
    processor,
    fake_uow,
    fake_ad_gateway,
    fake_analyzer,
    fake_account_gateway,
) -> None:
    for ad_id in (1, 2, 3):
        fake_ad_gateway.ads[ad_id] = make_ad(
            ad_id=ad_id,
            user_id=42,
            title=f"Fraud {ad_id}",
        )
    fake_analyzer.set_fraud(0.95)
    await processor.handle_event(1, "trace-1")
    await processor.handle_event(2, "trace-2")
    fake_account_gateway.error = AuthServiceUnavailableError("auth down")

    await processor.handle_event(3, "trace-3")

    third = [r for r in fake_uow.decisions.records.values() if r.ad_id == 3][0]
    assert third.applied_at is None
    assert any(e["event_type"] == "apply_failed" for e in fake_uow.audit.events)

    fake_account_gateway.error = None
    await processor.retry_pending()

    assert fake_uow.decisions.records[third.id].applied_at is not None
    assert len(fake_account_gateway.deleted) == 1
    assert fake_account_gateway.deleted[0][0] == 42
