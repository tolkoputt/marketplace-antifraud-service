from httpx import ASGITransport, AsyncClient

from src.fastapi import create_app
from src.presentation.api.dependencies import get_uow
from tests.conftest import FakeUnitOfWork, make_ad


async def test_health(monkeypatch) -> None:
    monkeypatch.setenv("LMS_LLM_API_KEY", "test-key")
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_internal_decisions_returns_records(monkeypatch) -> None:
    monkeypatch.setenv("LMS_LLM_API_KEY", "test-key")
    fake_uow = FakeUnitOfWork()
    ad = make_ad(ad_id=5)
    await fake_uow.decisions.create_if_absent(
        ad_id=ad.ad_id,
        user_id=ad.user_id,
        content_hash="hash-1",
        policy_version="policy-a-five-noul-ru-v1",
        dataset_version="jev-antifraud-dataset-v1",
        model="jev-1.14.0",
        probabilities={"fraud": 0.9},
        decision="block",
        reason_categories=["fraud"],
        uncertain_categories=[],
        reason="Объявление заблокировано: обнаружены признаки мошенничества.",
        raw_response={"model": "jev-1.14.0"},
        usage={"requests_charged": 5},
    )
    app = create_app()
    app.dependency_overrides[get_uow] = lambda: fake_uow
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/internal/decisions/5")

    assert response.status_code == 200
    items = response.json()
    assert len(items) == 1
    assert items[0]["ad_id"] == 5
    assert items[0]["decision"] == "block"
    assert items[0]["model"] == "jev-1.14.0"
    assert items[0]["reason_categories"] == ["fraud"]
