from abc import ABC, abstractmethod


class AdEventHandler(ABC):
    @abstractmethod
    async def handle_event(self, ad_id: int, trace_id: str) -> None: ...
