"""Проверка окружения: отвечают ли Qdrant, Anthropic и Voyage."""

from collections.abc import Callable
from dataclasses import dataclass

import anthropic
import voyageai
import voyageai.error
from qdrant_client import QdrantClient

from clear2run.config import Settings

TIMEOUT_SECONDS = 30


class MissingKeyError(Exception):
    """Ключ не задан ни в .env, ни в переменных окружения."""


@dataclass(frozen=True)
class CheckResult:
    name: str
    ok: bool
    detail: str


def check_qdrant(settings: Settings) -> str:
    client = QdrantClient(url=settings.qdrant_url, timeout=5, check_compatibility=False)
    try:
        return f"версия {client.info().version}"
    finally:
        client.close()


def check_anthropic(settings: Settings) -> str:
    if settings.anthropic_api_key is None:
        raise MissingKeyError("в .env нет ANTHROPIC_API_KEY")
    client = anthropic.Anthropic(
        api_key=settings.anthropic_api_key.get_secret_value(), timeout=TIMEOUT_SECONDS
    )
    response = client.messages.create(
        model=settings.answer_model,
        max_tokens=1024,
        output_config={"effort": "low"},
        messages=[{"role": "user", "content": "Reply with the single word: ok"}],
    )
    usage = response.usage
    return f"{response.model}, токены: {usage.input_tokens} вход / {usage.output_tokens} выход"


def _voyage_client(settings: Settings) -> voyageai.Client:
    if settings.voyage_api_key is None:
        raise MissingKeyError("в .env нет VOYAGE_API_KEY")
    return voyageai.Client(
        api_key=settings.voyage_api_key.get_secret_value(), timeout=TIMEOUT_SECONDS
    )


def check_voyage_embeddings(settings: Settings) -> str:
    result = _voyage_client(settings).embed(
        ["Lose 10 kg in one week!"], model=settings.embedding_model, input_type="query"
    )
    return f"{settings.embedding_model}, чисел в векторе: {len(result.embeddings[0])}"


def check_voyage_rerank(settings: Settings) -> str:
    documents = ["Rules about alcohol ads.", "Ads must not promise unrealistic weight loss."]
    result = _voyage_client(settings).rerank(
        "Lose 10 kg in one week!", documents, model=settings.rerank_model
    )
    return f"{settings.rerank_model}, оценено текстов: {len(result.results)}"


CHECKS: list[tuple[str, Callable[[Settings], str]]] = [
    ("Qdrant", check_qdrant),
    ("Anthropic", check_anthropic),
    ("Voyage: эмбеддинги", check_voyage_embeddings),
    ("Voyage: реранкер", check_voyage_rerank),
]


def explain_error(name: str, error: Exception) -> str:
    """Переводит частые ошибки в понятную подсказку, остальные показывает как есть."""
    if isinstance(error, MissingKeyError):
        return str(error)
    if isinstance(error, anthropic.AuthenticationError | voyageai.error.AuthenticationError):
        return "ключ не принят: проверь, что он скопирован целиком и не отозван"
    if isinstance(error, anthropic.RateLimitError | voyageai.error.RateLimitError):
        return f"превышен лимит запросов, подожди минуту и повтори ({error})"
    if name == "Qdrant":
        return f"не отвечает. Запущен ли он? docker compose up -d ({error})"
    return f"{type(error).__name__}: {error}"


def run_checks(settings: Settings) -> list[CheckResult]:
    """Запускает все проверки. Сбой одной не мешает остальным."""
    results = []
    for name, check in CHECKS:
        try:
            results.append(CheckResult(name, True, check(settings)))
        except Exception as error:  # диагностика должна показать любую ошибку, а не упасть
            results.append(CheckResult(name, False, explain_error(name, error)))
    return results
