from src.settings import Settings


def test_settings_reads_lms_llm_api_key(monkeypatch) -> None:
    monkeypatch.setenv("LMS_LLM_API_KEY", "secret-key")

    settings = Settings(_env_file=None)

    assert settings.lms_llm_api_key.get_secret_value() == "secret-key"
    assert settings.jev_api_url == "https://llm.python-labs.ru/v1/answers"
    assert settings.block_thresholds["fraud"] == 0.85
    assert settings.watch_thresholds["spam"] == 0.30
    assert settings.kafka_consumer_group == "antifraud-service"


def test_settings_uses_vlms_kafka_and_postgres_names(monkeypatch) -> None:
    monkeypatch.setenv("LMS_LLM_API_KEY", "secret-key")
    monkeypatch.setenv("KAFKA_BROKERS", "kafka:9092")
    monkeypatch.setenv("KAFKA_TOPIC_ADS", "market.ads")
    monkeypatch.setenv("POSTGRES_HOST", "pg")
    monkeypatch.setenv("POSTGRES_PORT", "5432")
    monkeypatch.setenv("POSTGRES_DATABASE_NAME", "db")
    monkeypatch.setenv("POSTGRES_USERNAME", "user")
    monkeypatch.setenv("POSTGRES_PASSWORD", "pass")

    settings = Settings(_env_file=None)

    assert settings.kafka_bootstrap_servers == "kafka:9092"
    assert settings.kafka_topic_ads == "market.ads"
    assert settings.database_url == "postgresql+asyncpg://user:pass@pg:5432/db"


def test_error_topic_defaults_to_topic_suffix(monkeypatch) -> None:
    monkeypatch.setenv("LMS_LLM_API_KEY", "secret-key")
    monkeypatch.setenv("KAFKA_TOPIC_ADS", "market.ads")

    settings = Settings(_env_file=None)

    assert settings.kafka_error_topic == "market.ads.errors"


def test_error_topic_can_be_overridden(monkeypatch) -> None:
    monkeypatch.setenv("LMS_LLM_API_KEY", "secret-key")
    monkeypatch.setenv("KAFKA_TOPIC_ADS", "market.ads")
    monkeypatch.setenv("KAFKA_TOPIC_ADS_ERRORS", "market.dlq")

    settings = Settings(_env_file=None)

    assert settings.kafka_error_topic == "market.dlq"
