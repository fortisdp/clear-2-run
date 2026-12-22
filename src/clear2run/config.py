"""Настройки проекта: читаются из переменных окружения и файла .env."""

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # env_ignore_empty: пустая строка в .env.example считается «не задано».
    model_config = SettingsConfigDict(env_file=".env", env_ignore_empty=True, extra="ignore")

    # SecretStr прячет значение при печати, чтобы ключ не попал в логи.
    anthropic_api_key: SecretStr | None = None
    voyage_api_key: SecretStr | None = None
    qdrant_url: str = "http://localhost:6333"

    answer_model: str = "claude-haiku-5-5"
    embedding_model: str = "voyage-4-lite"
    rerank_model: str = "rerank-3-lite"
