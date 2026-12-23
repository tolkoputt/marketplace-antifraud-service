import logging

import httpx

from src.application.exceptions import AuthServiceUnavailableError
from src.application.ports.services import AccountGateway
from src.tracing import TRACE_HEADER

logger = logging.getLogger(__name__)


class AuthServiceGateway(AccountGateway):
    def __init__(self, client: httpx.AsyncClient, base_url: str) -> None:
        self._client = client
        self._base_url = base_url.rstrip("/")

    async def soft_delete(self, user_id: int, trace_id: str) -> None:
        url = f"{self._base_url}/internal/users/{user_id}"
        try:
            response = await self._client.delete(
                url,
                headers={TRACE_HEADER: trace_id},
            )
        except httpx.HTTPError as exc:
            logger.warning("failed to soft delete user %s: %s", user_id, exc)
            raise AuthServiceUnavailableError(
                f"failed to soft delete user {user_id}"
            ) from exc
        if response.status_code not in (200, 204, 404):
            raise AuthServiceUnavailableError(
                f"auth service returned {response.status_code} for user {user_id}"
            )
