from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    lms_llm_api_key: SecretStr
    jev_api_url: str = "https://llm.python-labs.ru/v1/answers"
    jev_timeout_seconds: float = 30.0
