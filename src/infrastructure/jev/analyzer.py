from src.application.exceptions import AnalysisUnavailableError
from src.application.ports.analyzer import RiskAnalyzer
from src.domain.entities import AdDetails, RiskAnalysis
from src.domain.policy import CATEGORIES, Policy
from src.infrastructure.jev.client import JevClient, JevError


class JevRiskAnalyzer(RiskAnalyzer):
    def __init__(self, client: JevClient, policy: Policy) -> None:
        self._client = client
        self._policy = policy

    async def analyze(self, ad: AdDetails, trace_id: str) -> RiskAnalysis:
        state = self._policy.build_state(
            title=ad.title,
            description=ad.description,
            price=ad.price,
            category=ad.category,
            city=ad.city,
        )
        try:
            raw = await self._client.decide(state, self._policy.questions)
        except JevError as exc:
            raise AnalysisUnavailableError(f"Jev unavailable: {exc}") from exc

        try:
            answers = raw["answers"]
            probabilities = {
                category: float(answers[category]["noul"]) for category in CATEGORIES
            }
            self._policy.validate_probabilities(probabilities)
        except (KeyError, TypeError, ValueError) as exc:
            raise AnalysisUnavailableError(f"invalid Jev response: {exc}") from exc

        model = raw.get("model")
        usage = raw.get("usage")
        return RiskAnalysis(
            probabilities=probabilities,
            model=model if isinstance(model, str) else None,
            usage=usage if isinstance(usage, dict) else None,
            raw_response=raw,
        )
