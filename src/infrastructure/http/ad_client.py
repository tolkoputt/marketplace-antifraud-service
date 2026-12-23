import logging
from typing import Any

import httpx

from src.application.exceptions import AdServiceUnavailableError
from src.application.ports.services import AdGateway
from src.domain.entities import AdDetails
from src.tracing import TRACE_HEADER

logger = logging.getLogger(__name__)


class AdServiceGateway(AdGateway):
    def __init__(self, client: httpx.AsyncClient, base_url: str) -> None:
        self._client = client
        self._base_url = base_url.rstrip("/")

    async def get(self, ad_id: int, trace_id: str) -> AdDetails | None:
        url = f"{self._base_url}/internal/ads/{ad_id}"
        try:
            response = await self._client.get(
                url,
                headers={TRACE_HEADER: trace_id},
            )
        except httpx.HTTPError as exc:
            logger.warning("failed to fetch ad %s: %s", ad_id, exc)
            raise AdServiceUnavailableError(f"failed to fetch ad {ad_id}") from exc
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            raise AdServiceUnavailableError(
                f"ad service returned {response.status_code} for ad {ad_id}"
            )
        return _parse_ad(response.json())

    async def block(
        self,
        ad_id: int,
        reason: str,
        trace_id: str,
    ) -> AdDetails | None:
        url = f"{self._base_url}/internal/ads/{ad_id}/block"
        try:
            response = await self._client.post(
                url,
                headers={TRACE_HEADER: trace_id},
                json={"reason": reason},
            )
        except httpx.HTTPError as exc:
            logger.warning("failed to block ad %s: %s", ad_id, exc)
            raise AdServiceUnavailableError(f"failed to block ad {ad_id}") from exc
        if response.status_code in (404, 409):
            return None
        if response.status_code != 200:
            raise AdServiceUnavailableError(
                f"ad service returned {response.status_code} blocking ad {ad_id}"
            )
        return _parse_ad(response.json())


def _parse_ad(data: dict[str, Any]) -> AdDetails:
    return AdDetails(
        ad_id=data["id"],
        user_id=data["user_id"],
        title=data["title"],
        description=data["description"],
        price=data["price"],
        category=data["category"],
        city=data["city"],
        status=data["status"],
    )
