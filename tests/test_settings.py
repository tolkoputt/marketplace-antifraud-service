from src.settings import Settings


def test_settings_reads_lms_llm_api_key(monkeypatch) -> None:
    monkeypatch.setenv("LMS_LLM_API_KEY", "secret-key")

    settings = Settings(_env_file=None)

    assert settings.lms_llm_api_key.get_secret_value() == "secret-key"
    assert settings.jev_api_url == "https://llm.python-labs.ru/v1/answers"
