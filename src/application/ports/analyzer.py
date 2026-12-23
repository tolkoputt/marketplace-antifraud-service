from abc import ABC, abstractmethod

from src.domain.entities import AdDetails, RiskAnalysis


class RiskAnalyzer(ABC):
    @abstractmethod
    async def analyze(self, ad: AdDetails, trace_id: str) -> RiskAnalysis: ...
