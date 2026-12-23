import asyncio
import logging
import typing
from datetime import UTC, datetime

from aiokafka import AIOKafkaConsumer

from src.application.exceptions import AdServiceUnavailableError
from src.application.ports.errors import EventErrorPublisher
from src.application.ports.usecases import AdEventHandler
from src.application.services.ad_events import (
    PROCESSED_EVENTS,
    InvalidAdEventError,
    parse_ad_event,
)
from src.tracing import (
    TRACE_HEADER,
    new_trace_id,
    normalize_trace_id,
    reset_trace_id,
    set_trace_id,
)

logger = logging.getLogger(__name__)


class KafkaAdsConsumer:
    def __init__(
        self,
        consumer: AIOKafkaConsumer,
        handler: AdEventHandler,
        error_publisher: EventErrorPublisher,
        error_topic: str,
        max_attempts: int = 3,
        retry_backoff_seconds: float = 0.5,
    ) -> None:
        self._consumer = consumer
        self._handler = handler
        self._error_publisher = error_publisher
        self._error_topic = error_topic
        self._max_attempts = max_attempts
        self._retry_backoff_seconds = retry_backoff_seconds

    async def run(self) -> None:
        async for msg in self._consumer:
            trace_id = self._extract_trace_id(msg)
            token = set_trace_id(trace_id)
            try:
                try:
                    event = parse_ad_event(msg.value)
                except InvalidAdEventError as exc:
                    logger.warning(
                        "invalid kafka message topic=%s partition=%s "
                        "offset=%s reason=%s",
                        msg.topic,
                        msg.partition,
                        msg.offset,
                        exc,
                    )
                    await self._publish_error(
                        msg,
                        trace_id,
                        error_type="validation_error",
                        reason=str(exc),
                    )
                else:
                    if event.event in PROCESSED_EVENTS:
                        await self._handle_with_retry(
                            msg,
                            event.ad_id,
                            trace_id,
                        )
                    else:
                        logger.info(
                            "ignoring event=%s ad_id=%s topic=%s "
                            "partition=%s offset=%s",
                            event.event,
                            event.ad_id,
                            msg.topic,
                            msg.partition,
                            msg.offset,
                        )
                logger.info(
                    "handled message topic=%s partition=%s offset=%s",
                    msg.topic,
                    msg.partition,
                    msg.offset,
                )
                await self._consumer.commit()
            except Exception:
                logger.exception(
                    "failed to handle message topic=%s partition=%s offset=%s",
                    msg.topic,
                    msg.partition,
                    msg.offset,
                )
                raise
            finally:
                reset_trace_id(token)

    def _extract_trace_id(self, msg: typing.Any) -> str:
        for key, value in msg.headers or ():
            if key == TRACE_HEADER:
                if isinstance(value, bytes):
                    try:
                        return normalize_trace_id(value.decode("utf-8"))
                    except UnicodeDecodeError:
                        return new_trace_id()
                if isinstance(value, str):
                    return normalize_trace_id(value)
                return new_trace_id()
        return new_trace_id()

    async def _handle_with_retry(
        self,
        msg: typing.Any,
        ad_id: int,
        trace_id: str,
    ) -> None:
        for attempt in range(1, self._max_attempts + 1):
            try:
                await self._handler.handle_event(ad_id, trace_id)
                return
            except AdServiceUnavailableError as exc:
                if attempt >= self._max_attempts:
                    logger.error(
                        "message moved to error topic after %d attempts "
                        "topic=%s partition=%s offset=%s ad_id=%s",
                        attempt,
                        msg.topic,
                        msg.partition,
                        msg.offset,
                        ad_id,
                    )
                    await self._publish_error(
                        msg,
                        trace_id,
                        error_type="processing_error",
                        reason=str(exc),
                    )
                    return
                logger.warning(
                    "ad service unavailable while handling message, "
                    "attempt=%d/%d topic=%s partition=%s offset=%s",
                    attempt,
                    self._max_attempts,
                    msg.topic,
                    msg.partition,
                    msg.offset,
                )
                await asyncio.sleep(self._retry_backoff_seconds * attempt)
            except Exception as exc:
                logger.exception(
                    "unexpected error handling message topic=%s partition=%s offset=%s",
                    msg.topic,
                    msg.partition,
                    msg.offset,
                )
                await self._publish_error(
                    msg,
                    trace_id,
                    error_type="processing_error",
                    reason=f"{type(exc).__name__}: {exc}",
                )
                return

    async def _publish_error(
        self,
        msg: typing.Any,
        trace_id: str,
        *,
        error_type: str,
        reason: str,
    ) -> None:
        payload = {
            "error_type": error_type,
            "reason": reason,
            "source_topic": msg.topic,
            "source_partition": msg.partition,
            "source_offset": msg.offset,
            "original_value": msg.value,
            "failed_at": datetime.now(UTC).isoformat(),
        }
        await self._error_publisher.publish_error(
            topic=self._error_topic,
            payload=payload,
            trace_id=trace_id,
        )
