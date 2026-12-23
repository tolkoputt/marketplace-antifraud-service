from abc import ABC, abstractmethod
from typing import Any


class EventErrorPublisher(ABC):
    @abstractmethod
    async def publish_error(
        self,
        *,
        topic: str,
        payload: dict[str, Any],
        trace_id: str,
    ) -> None: ...
