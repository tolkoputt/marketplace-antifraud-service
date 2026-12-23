import typing
from dataclasses import dataclass

import pytest

from src.application.exceptions import AdServiceUnavailableError
from src.application.ports.errors import EventErrorPublisher
from src.application.ports.usecases import AdEventHandler
from src.infrastructure.messaging.decoding import decode_json_message
from src.infrastructure.messaging.kafka_consumer import KafkaAdsConsumer
from src.tracing import TRACE_HEADER, get_trace_id


@dataclass
class FakeMessage:
    value: typing.Any
    headers: list[tuple[str, bytes]] | None = None
    topic: str = "ads"
    partition: int = 0
    offset: int = 0


class FakeConsumer:
    def __init__(self, messages: list[FakeMessage]) -> None:
        self._messages = iter(messages)
        self.commits = 0

    def __aiter__(self) -> "FakeConsumer":
        return self

    async def __anext__(self) -> FakeMessage:
        try:
            return next(self._messages)
        except StopIteration as exc:
            raise StopAsyncIteration from exc

    async def commit(self) -> None:
        self.commits += 1


class FakeHandler(AdEventHandler):
    def __init__(self, failures: int = 0) -> None:
        self.failures = failures
        self.calls: list[tuple[int, str]] = []

    async def handle_event(self, ad_id: int, trace_id: str) -> None:
        self.calls.append((ad_id, trace_id))
        if self.failures > 0:
            self.failures -= 1
            raise AdServiceUnavailableError("ad down")


class FakeErrorPublisher(EventErrorPublisher):
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.published: list[dict] = []

    async def publish_error(
        self,
        *,
        topic: str,
        payload: dict[str, typing.Any],
        trace_id: str,
    ) -> None:
        if self.error is not None:
            raise self.error
        self.published.append(
            {"topic": topic, "payload": payload, "trace_id": trace_id}
        )


def _consumer_for(
    messages: list[FakeMessage],
    handler: FakeHandler,
    *,
    max_attempts: int = 3,
    error_publisher: FakeErrorPublisher | None = None,
) -> tuple[KafkaAdsConsumer, FakeConsumer, FakeErrorPublisher]:
    raw = FakeConsumer(messages)
    publisher = error_publisher or FakeErrorPublisher()
    consumer = KafkaAdsConsumer(
        consumer=raw,  # type: ignore[arg-type]
        handler=handler,
        error_publisher=publisher,
        error_topic="ads.errors",
        max_attempts=max_attempts,
        retry_backoff_seconds=0,
    )
    return consumer, raw, publisher


@pytest.mark.asyncio
async def test_consumer_handles_created_and_updated_with_trace_header() -> None:
    handler = FakeHandler()
    messages = [
        FakeMessage(
            value={"event": "ad.created", "payload": {"ad_id": 1}},
            headers=[(TRACE_HEADER, b"trace-1")],
        ),
        FakeMessage(
            value={"event": "ad.updated", "payload": {"ad_id": 2}},
            headers=[(TRACE_HEADER, b"trace-2")],
        ),
    ]
    consumer, raw, publisher = _consumer_for(messages, handler)

    await consumer.run()

    assert handler.calls == [(1, "trace-1"), (2, "trace-2")]
    assert raw.commits == 2
    assert publisher.published == []
    assert get_trace_id() is None


@pytest.mark.asyncio
async def test_consumer_ignores_deleted_and_blocked_events() -> None:
    handler = FakeHandler()
    messages = [
        FakeMessage(value={"event": "ad.deleted", "payload": {"ad_id": 3}}),
        FakeMessage(value={"event": "ad.blocked", "payload": {"ad_id": 4}}),
    ]
    consumer, raw, publisher = _consumer_for(messages, handler)

    await consumer.run()

    assert handler.calls == []
    assert raw.commits == 2
    assert publisher.published == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "value",
    [
        "not-a-dict",
        {"payload": {"ad_id": 1}},
        {"event": "", "payload": {"ad_id": 1}},
        {"event": "ad.created"},
        {"event": "ad.created", "payload": {"ad_id": "1"}},
        {"event": "ad.created", "payload": {"ad_id": True}},
        {"event": "ad.created", "payload": {"ad_id": 0}},
        {"event": "ad.unknown", "payload": {"ad_id": 1}},
    ],
)
async def test_consumer_sends_invalid_message_to_error_topic(
    value: typing.Any,
) -> None:
    handler = FakeHandler()
    consumer, raw, publisher = _consumer_for(
        [
            FakeMessage(
                value=value,
                headers=[(TRACE_HEADER, b"bad-trace")],
                offset=7,
            )
        ],
        handler,
    )

    await consumer.run()

    assert handler.calls == []
    assert raw.commits == 1
    assert len(publisher.published) == 1
    event = publisher.published[0]
    assert event["topic"] == "ads.errors"
    assert event["trace_id"] == "bad-trace"
    assert event["payload"]["error_type"] == "validation_error"
    assert event["payload"]["source_offset"] == 7
    assert event["payload"]["original_value"] == value
    assert get_trace_id() is None


@pytest.mark.asyncio
async def test_consumer_retries_ad_unavailable_with_same_trace() -> None:
    handler = FakeHandler(failures=2)
    consumer, raw, publisher = _consumer_for(
        [
            FakeMessage(
                value={"event": "ad.created", "payload": {"ad_id": 4}},
                headers=[(TRACE_HEADER, b"retry-trace")],
            )
        ],
        handler,
        max_attempts=3,
    )

    await consumer.run()

    assert handler.calls == [
        (4, "retry-trace"),
        (4, "retry-trace"),
        (4, "retry-trace"),
    ]
    assert raw.commits == 1
    assert publisher.published == []
    assert get_trace_id() is None


@pytest.mark.asyncio
async def test_consumer_sends_poison_message_to_error_topic_and_commits() -> None:
    handler = FakeHandler(failures=5)
    consumer, raw, publisher = _consumer_for(
        [
            FakeMessage(
                value={"event": "ad.created", "payload": {"ad_id": 5}},
                headers=[(TRACE_HEADER, b"poison-trace")],
                offset=11,
            )
        ],
        handler,
        max_attempts=2,
    )

    await consumer.run()

    assert len(handler.calls) == 2
    assert raw.commits == 1
    assert len(publisher.published) == 1
    error = publisher.published[0]
    assert error["trace_id"] == "poison-trace"
    assert error["payload"]["error_type"] == "processing_error"
    assert error["payload"]["source_offset"] == 11
    assert "ad down" in error["payload"]["reason"]
    assert get_trace_id() is None


@pytest.mark.asyncio
async def test_consumer_sends_unexpected_error_to_error_topic() -> None:
    class BrokenHandler(AdEventHandler):
        async def handle_event(self, ad_id: int, trace_id: str) -> None:
            raise RuntimeError("boom")

    consumer, raw, publisher = _consumer_for(
        [FakeMessage(value={"event": "ad.created", "payload": {"ad_id": 6}})],
        BrokenHandler(),  # type: ignore[arg-type]
        max_attempts=3,
    )

    await consumer.run()

    assert raw.commits == 1
    assert len(publisher.published) == 1
    assert publisher.published[0]["payload"]["error_type"] == "processing_error"
    assert "RuntimeError: boom" in publisher.published[0]["payload"]["reason"]


@pytest.mark.asyncio
async def test_consumer_does_not_commit_when_error_topic_unavailable() -> None:
    publisher = FakeErrorPublisher(error=RuntimeError("kafka down"))
    consumer, raw, _ = _consumer_for(
        [FakeMessage(value={"event": "ad.created", "payload": {"ad_id": 7}})],
        FakeHandler(failures=5),
        max_attempts=1,
        error_publisher=publisher,
    )

    with pytest.raises(RuntimeError):
        await consumer.run()

    assert raw.commits == 0
    assert get_trace_id() is None


@pytest.mark.asyncio
async def test_consumer_generates_trace_id_when_header_invalid() -> None:
    handler = FakeHandler()
    consumer, raw, _ = _consumer_for(
        [
            FakeMessage(
                value={"event": "ad.created", "payload": {"ad_id": 8}},
                headers=[(TRACE_HEADER, b"bad value!")],
            )
        ],
        handler,
    )

    await consumer.run()

    trace_id = handler.calls[0][1]
    assert len(trace_id) == 32
    assert all(ch in "0123456789abcdef" for ch in trace_id)


def test_decode_json_message_returns_raw_text_on_invalid_json() -> None:
    assert decode_json_message(b'{"event": "ad.created"}') == {"event": "ad.created"}
    assert decode_json_message(b"not json") == "not json"
    assert decode_json_message(b"\xff\xfe") == "\ufffd\ufffd"


@pytest.mark.asyncio
async def test_kafka_error_publisher_sends_trace_header() -> None:
    import json

    from src.infrastructure.messaging.error_publisher import KafkaErrorPublisher

    class FakeProducer:
        def __init__(self) -> None:
            self.sent: list[dict] = []

        async def send_and_wait(
            self,
            topic: str,
            *,
            value: bytes,
            headers: list[tuple[str, bytes]],
        ) -> None:
            self.sent.append({"topic": topic, "value": value, "headers": headers})

    producer = FakeProducer()
    publisher = KafkaErrorPublisher(producer)  # type: ignore[arg-type]

    await publisher.publish_error(
        topic="ads.errors",
        payload={"error_type": "validation_error", "reason": "bad"},
        trace_id="trace-err",
    )

    assert producer.sent == [
        {
            "topic": "ads.errors",
            "value": json.dumps(
                {"error_type": "validation_error", "reason": "bad"},
                ensure_ascii=False,
            ).encode("utf-8"),
            "headers": [(TRACE_HEADER, b"trace-err")],
        }
    ]
