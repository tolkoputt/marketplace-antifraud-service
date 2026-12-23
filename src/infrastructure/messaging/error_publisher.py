import json
from typing import Any

from aiokafka import AIOKafkaProducer

from src.application.ports.errors import EventErrorPublisher
from src.tracing import TRACE_HEADER


class KafkaErrorPublisher(EventErrorPublisher):
    def __init__(self, producer: AIOKafkaProducer) -> None:
        self._producer = producer

    async def publish_error(
        self,
        *,
        topic: str,
        payload: dict[str, Any],
        trace_id: str,
    ) -> None:
        await self._producer.send_and_wait(
            topic,
            value=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers=[(TRACE_HEADER, trace_id.encode("ascii"))],
        )
