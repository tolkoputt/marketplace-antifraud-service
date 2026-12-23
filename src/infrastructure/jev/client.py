from typing import Any

import httpx


class JevError(RuntimeError):
    pass


class JevClient:
    def __init__(
        self,
        client: httpx.AsyncClient,
        api_url: str,
        api_key: str,
    ) -> None:
        self._client = client
        self._api_url = api_url
        self._api_key = api_key

    async def decide(
        self,
        state: str,
        questions: dict[str, Any],
    ) -> dict[str, Any]:
        try:
            response = await self._client.post(
                self._api_url,
                headers={"x-api-key": self._api_key},
                json={"state": state, "questions": questions},
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise JevError(f"Jev request failed: {exc}") from exc
        return response.json()
