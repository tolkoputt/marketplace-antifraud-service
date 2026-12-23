from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    lms_llm_api_key: SecretStr
    jev_api_url: str = "https://llm.python-labs.ru/v1/answers"
    jev_timeout_seconds: float = 30.0

    postgres_host: str = "localhost"
    postgres_database_name: str = "antifraud_db"
    postgres_password: str = "postgres"
    postgres_port: int = 5436
    postgres_username: str = "postgres"

    kafka_bootstrap_servers: str = Field(
        default="localhost:9092",
        validation_alias=AliasChoices("KAFKA_BOOTSTRAP_SERVERS", "KAFKA_BROKERS"),
    )
    kafka_topic_ads: str = Field(
        default="ads",
        validation_alias=AliasChoices("KAFKA_TOPIC_ADS", "KAFKA_TOPIC_MARKETPLACE_ADS"),
    )
    kafka_consumer_group: str = "antifraud-service"
    kafka_topic_errors: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "KAFKA_TOPIC_ADS_ERRORS",
            "KAFKA_TOPIC_ERRORS",
        ),
    )
    kafka_max_attempts: int = 3
    kafka_retry_backoff_seconds: float = 0.5
    ad_service_url: str = "http://localhost:8002"
    auth_service_url: str = "http://localhost:8000"

    fraud_block_threshold: float = 0.85
    spam_block_threshold: float = 0.70
    unwanted_advertising_block_threshold: float = 0.70
    threats_block_threshold: float = 0.70
    violence_block_threshold: float = 0.70
    fraud_watch_threshold: float = 0.50
    spam_watch_threshold: float = 0.30
    unwanted_advertising_watch_threshold: float = 0.30
    threats_watch_threshold: float = 0.30
    violence_watch_threshold: float = 0.30

    fraud_window_days: int = 7
    fraud_block_limit: int = 3
    retry_delay_seconds: int = 300
    retry_poll_seconds: float = 60.0
    retry_batch_size: int = 20

    @property
    def database_url(self) -> str:
        return (
            "postgresql+asyncpg://"
            f"{self.postgres_username}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}"
            f"/{self.postgres_database_name}"
        )

    @property
    def kafka_error_topic(self) -> str:
        return self.kafka_topic_errors or f"{self.kafka_topic_ads}.errors"

    @property
    def block_thresholds(self) -> dict[str, float]:
        return {
            "fraud": self.fraud_block_threshold,
            "spam": self.spam_block_threshold,
            "unwanted_advertising": self.unwanted_advertising_block_threshold,
            "threats": self.threats_block_threshold,
            "violence": self.violence_block_threshold,
        }

    @property
    def watch_thresholds(self) -> dict[str, float]:
        return {
            "fraud": self.fraud_watch_threshold,
            "spam": self.spam_watch_threshold,
            "unwanted_advertising": self.unwanted_advertising_watch_threshold,
            "threats": self.threats_watch_threshold,
            "violence": self.violence_watch_threshold,
        }
