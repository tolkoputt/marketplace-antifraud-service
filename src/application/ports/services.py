from abc import ABC, abstractmethod

from src.domain.entities import AdDetails


class AdGateway(ABC):
    @abstractmethod
    async def get(self, ad_id: int, trace_id: str) -> AdDetails | None: ...

    @abstractmethod
    async def block(
        self,
        ad_id: int,
        reason: str,
        trace_id: str,
    ) -> AdDetails | None: ...


class AccountGateway(ABC):
    @abstractmethod
    async def soft_delete(self, user_id: int, trace_id: str) -> None: ...
