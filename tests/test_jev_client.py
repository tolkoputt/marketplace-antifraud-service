import json

import httpx
import pytest

from src.infrastructure.jev.client import JevClient, JevError


async def test_decide_sends_gateway_request() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["api_key"] = request.headers.get("x-api-key")
        captured["content_type"] = request.headers.get("Content-Type")
        captured["body"] = json.loads(request.read())
        return httpx.Response(
            200,
            json={
                "model": "jev-1.16.0",
                "answers": {"fraud": {"type": "noul", "noul": 0.1}},
                "usage": {"requests_charged": 5, "remaining_requests": 995},
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        jev = JevClient(
            client=http_client,
            api_url="https://llm.example.test/v1/answers",
            api_key="test-key",
        )
        result = await jev.decide(
            state="Продам телефон",
            questions={"fraud": {"type": "noul", "instructions": "Fraud?"}},
        )

    assert captured["url"] == "https://llm.example.test/v1/answers"
    assert captured["api_key"] == "test-key"
    assert captured["content_type"] == "application/json"
    assert captured["body"] == {
        "state": "Продам телефон",
        "questions": {"fraud": {"type": "noul", "instructions": "Fraud?"}},
    }
    assert "model" not in captured["body"]
    assert result["answers"]["fraud"]["noul"] == 0.1
    assert result["usage"]["requests_charged"] == 5


async def test_decide_wraps_http_errors() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "unauthorized"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        jev = JevClient(
            client=http_client,
            api_url="https://llm.example.test/v1/answers",
            api_key="bad",
        )
        with pytest.raises(JevError):
            await jev.decide(state="x", questions={})
