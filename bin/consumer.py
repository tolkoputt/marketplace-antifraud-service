import asyncio

import httpx
from aiokafka import AIOKafkaConsumer, AIOKafkaProducer

from src.application.services.retry_worker import AnalysisRetryWorker
from src.application.usecases.process_ad import AntifraudProcessor
from src.domain.policy import build_policy
from src.infrastructure.http.ad_client import AdServiceGateway
from src.infrastructure.http.auth_client import AuthServiceGateway
from src.infrastructure.jev.analyzer import JevRiskAnalyzer
from src.infrastructure.jev.client import JevClient
from src.infrastructure.logging import configure_logging
from src.infrastructure.messaging.decoding import decode_json_message
from src.infrastructure.messaging.error_publisher import KafkaErrorPublisher
from src.infrastructure.messaging.kafka_consumer import KafkaAdsConsumer
from src.infrastructure.persistence.database import (
    create_engine,
    create_session_factory,
)
from src.infrastructure.persistence.uow import SQLAlchemyUnitOfWork
from src.settings import Settings


async def main() -> None:
    configure_logging()
    settings = Settings()
    engine = create_engine(settings)
    session_factory = create_session_factory(engine)
    uow_factory = lambda: SQLAlchemyUnitOfWork(session_factory)  # noqa: E731
    policy = build_policy(
        block_thresholds=settings.block_thresholds,
        watch_thresholds=settings.watch_thresholds,
    )

    consumer = AIOKafkaConsumer(
        settings.kafka_topic_ads,
        bootstrap_servers=settings.kafka_bootstrap_servers,
        group_id=settings.kafka_consumer_group,
        value_deserializer=decode_json_message,
        enable_auto_commit=False,
        auto_offset_reset="earliest",
    )
    producer = AIOKafkaProducer(
        bootstrap_servers=settings.kafka_bootstrap_servers,
        acks="all",
    )

    async with (
        httpx.AsyncClient(timeout=5.0) as service_client,
        httpx.AsyncClient(timeout=settings.jev_timeout_seconds) as jev_http,
    ):
        ad_gateway = AdServiceGateway(service_client, settings.ad_service_url)
        account_gateway = AuthServiceGateway(
            service_client,
            settings.auth_service_url,
        )
        jev_client = JevClient(
            client=jev_http,
            api_url=settings.jev_api_url,
            api_key=settings.lms_llm_api_key.get_secret_value(),
        )
        processor = AntifraudProcessor(
            uow_factory=uow_factory,
            ad_gateway=ad_gateway,
            account_gateway=account_gateway,
            analyzer=JevRiskAnalyzer(jev_client, policy),
            policy=policy,
            fraud_window_days=settings.fraud_window_days,
            fraud_block_limit=settings.fraud_block_limit,
            retry_delay_seconds=settings.retry_delay_seconds,
            batch_size=settings.retry_batch_size,
        )
        retry_worker = AnalysisRetryWorker(
            processor,
            poll_seconds=settings.retry_poll_seconds,
        )
        consumer_handler = KafkaAdsConsumer(
            consumer=consumer,
            handler=processor,
            error_publisher=KafkaErrorPublisher(producer),
            error_topic=settings.kafka_error_topic,
            max_attempts=settings.kafka_max_attempts,
            retry_backoff_seconds=settings.kafka_retry_backoff_seconds,
        )
        await producer.start()
        await consumer.start()
        retry_task = asyncio.create_task(retry_worker.run())
        try:
            await consumer_handler.run()
        finally:
            retry_task.cancel()
            await asyncio.gather(retry_task, return_exceptions=True)
            await consumer.stop()
            await producer.stop()
            await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
