import asyncio
import logging

from src.application.usecases.process_ad import AntifraudProcessor

logger = logging.getLogger(__name__)


class AnalysisRetryWorker:
    def __init__(
        self,
        processor: AntifraudProcessor,
        poll_seconds: float = 60.0,
    ) -> None:
        self._processor = processor
        self._poll_seconds = poll_seconds

    async def run_once(self) -> None:
        await self._processor.retry_pending()

    async def run(self) -> None:
        while True:
            try:
                await self.run_once()
            except Exception:
                logger.exception("antifraud retry worker iteration failed")
            await asyncio.sleep(self._poll_seconds)
