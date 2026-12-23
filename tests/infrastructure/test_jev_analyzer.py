import json

import httpx
import pytest

from src.application.exceptions import AnalysisUnavailableError
from src.application.ports.analyzer import RiskAnalyzer
from src.domain.policy import CATEGORIES, build_policy
from src.infrastructure.jev.analyzer import JevRiskAnalyzer
from src.infrastructure.jev.client import JevClient
from tests.conftest import make_ad


def _answer_payload(overrides: dict[str, float] | None = None) -> dict:
    values = {category: 0.01 for category in CATEGORIES}
    values.update(overrides or {})
    return {
        "model": "jev-1.14.0",
        "answers": {
            category: {"type": "noul", "noul": value}
            for category, value in values.items()
        },
        "usage": {"requests_charged": 5, "remaining_requests": 10},
    }


async def test_analyzer_sends_policy_questions_and_parses_model() -> None:
    policy = build_policy()
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.read())
        return httpx.Response(200, json=_answer_payload({"fraud": 0.95}))

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
    ) as http_client:
        analyzer: RiskAnalyzer = JevRiskAnalyzer(
            JevClient(http_client, "https://llm.example.test/v1/answers", "key"),
            policy,
        )
        result = await analyzer.analyze(make_ad(title="Fraud"), "trace-1")

    assert result.model == "jev-1.14.0"
    assert result.probabilities["fraud"] == 0.95
    assert result.usage == {"requests_charged": 5, "remaining_requests": 10}
    assert result.raw_response is not None
    assert "Заголовок: Fraud" in captured["body"]["state"]
    assert captured["body"]["questions"] == policy.questions
    assert "model" not in captured["body"]


async def test_analyzer_wraps_jev_http_error() -> None:
    policy = build_policy()

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
    ) as http_client:
        analyzer = JevRiskAnalyzer(
            JevClient(http_client, "https://llm.example.test/v1/answers", "key"),
            policy,
        )
        with pytest.raises(AnalysisUnavailableError):
            await analyzer.analyze(make_ad(), "trace-1")


@pytest.mark.parametrize(
    "payload",
    [
        {"model": "jev", "answers": {}},
        {
            "model": "jev",
            "answers": {
                category: {"type": "noul", "noul": 2.0} for category in CATEGORIES
            },
        },
        {"model": "jev", "answers": {"fraud": {"noul": "bad"}}},
    ],
)
async def test_analyzer_rejects_malformed_response(payload: dict) -> None:
    policy = build_policy()

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
    ) as http_client:
        analyzer = JevRiskAnalyzer(
            JevClient(http_client, "https://llm.example.test/v1/answers", "key"),
            policy,
        )
        with pytest.raises(AnalysisUnavailableError):
            await analyzer.analyze(make_ad(), "trace-1")
