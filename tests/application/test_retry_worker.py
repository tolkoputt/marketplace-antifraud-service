import pytest

from src.application.services.retry_worker import AnalysisRetryWorker


class FakeProcessor:
    def __init__(self) -> None:
        self.calls = 0

    async def retry_pending(self) -> None:
        self.calls += 1


@pytest.mark.asyncio
async def test_retry_worker_run_once_delegates_to_processor() -> None:
    processor = FakeProcessor()
    worker = AnalysisRetryWorker(processor, poll_seconds=0)  # type: ignore[arg-type]

    await worker.run_once()

    assert processor.calls == 1
