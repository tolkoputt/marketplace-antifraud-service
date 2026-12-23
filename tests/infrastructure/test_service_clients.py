import json

import httpx
import pytest

from src.application.exceptions import (
    AdServiceUnavailableError,
    AuthServiceUnavailableError,
)
from src.infrastructure.http.ad_client import AdServiceGateway
from src.infrastructure.http.auth_client import AuthServiceGateway
from src.tracing import TRACE_HEADER


def _ad_payload(**overrides) -> dict:
    data = {
        "id": 5,
        "user_id": 10,
        "title": "MacBook",
        "description": "d",
        "price": 100,
        "category": "c",
        "city": "x",
        "status": "active",
    }
    data.update(overrides)
    return data


async def test_ad_gateway_get_and_block_send_trace_header() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.method == "GET":
            return httpx.Response(200, json=_ad_payload())
        return httpx.Response(
            200,
            json=_ad_payload(status="blocked"),
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        base_url="http://ad",
    ) as client:
        gateway = AdServiceGateway(client, "http://ad")
        ad = await gateway.get(5, trace_id="ad-trace")
        blocked = await gateway.block(5, "reason", trace_id="block-trace")

    assert ad is not None and ad.ad_id == 5 and ad.user_id == 10
    assert blocked is not None and blocked.status == "blocked"
    assert requests[0].headers[TRACE_HEADER] == "ad-trace"
    assert requests[1].headers[TRACE_HEADER] == "block-trace"
    assert json.loads(requests[1].read()) == {"reason": "reason"}
    assert requests[0].url.path == "/internal/ads/5"
    assert requests[1].url.path == "/internal/ads/5/block"


@pytest.mark.parametrize("status", [404, 409])
async def test_ad_gateway_block_returns_none_for_inactive_ad(status: int) -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(status))
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://ad",
    ) as client:
        result = await AdServiceGateway(client, "http://ad").block(
            5,
            "reason",
            trace_id="trace",
        )

    assert result is None


async def test_ad_gateway_errors_on_network_and_5xx() -> None:
    def server_error(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(server_error),
        base_url="http://ad",
    ) as client:
        with pytest.raises(AdServiceUnavailableError):
            await AdServiceGateway(client, "http://ad").get(5, "trace")

    def network_error(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("unreachable", request=request)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(network_error),
        base_url="http://ad",
    ) as client:
        with pytest.raises(AdServiceUnavailableError):
            await AdServiceGateway(client, "http://ad").block(5, "r", "trace")


async def test_auth_gateway_soft_delete() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(204)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        base_url="http://auth",
    ) as client:
        await AuthServiceGateway(client, "http://auth").soft_delete(
            7,
            trace_id="auth-trace",
        )

    assert requests[0].method == "DELETE"
    assert requests[0].url.path == "/internal/users/7"
    assert requests[0].headers[TRACE_HEADER] == "auth-trace"


@pytest.mark.parametrize("status", [204, 404])
async def test_auth_gateway_accepts_absent_user(status: int) -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(status))
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://auth",
    ) as client:
        await AuthServiceGateway(client, "http://auth").soft_delete(7, "trace")


async def test_auth_gateway_errors_on_5xx_and_network() -> None:
    def server_error(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(server_error),
        base_url="http://auth",
    ) as client:
        with pytest.raises(AuthServiceUnavailableError):
            await AuthServiceGateway(client, "http://auth").soft_delete(7, "trace")

    def network_error(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("unreachable", request=request)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(network_error),
        base_url="http://auth",
    ) as client:
        with pytest.raises(AuthServiceUnavailableError):
            await AuthServiceGateway(client, "http://auth").soft_delete(7, "trace")
