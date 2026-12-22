"""Команды проекта. Запуск: uv run clear2run <команда>."""

from pathlib import Path

import httpx
import typer

from clear2run.config import Settings
from clear2run.corpus.clean import build_google, save_sections
from clear2run.corpus.download import HEADERS, crawl, load_pages
from clear2run.corpus.sources import GOOGLE
from clear2run.doctor import run_checks

app = typer.Typer(no_args_is_help=True, help="Проверка рекламы по правилам Meta и Google Ads.")

corpus_app = typer.Typer(no_args_is_help=True, help="Сбор и очистка правил.")
app.add_typer(corpus_app, name="corpus")

RAW_GOOGLE = Path("data/raw/google")
CORPUS_GOOGLE = Path("data/corpus/google.json")


@app.callback()
def main() -> None:
    """Без этой функции typer убрал бы имя команды, пока команда всего одна."""


@app.command()
def doctor() -> None:
    """Проверить, что Qdrant запущен, а ключи Anthropic и Voyage работают."""
    results = run_checks(Settings())
    for result in results:
        typer.echo(f"{'OK    ' if result.ok else 'ОШИБКА'}  {result.name}: {result.detail}")
    if not all(result.ok for result in results):
        raise typer.Exit(code=1)


@corpus_app.command()
def download(
    refresh: bool = typer.Option(False, help="Скачать заново, даже если страница уже есть."),
) -> None:
    """Скачать страницы правил Google в data/raw."""
    with httpx.Client(headers=HEADERS, timeout=30, follow_redirects=True) as client:
        pages = crawl(GOOGLE, RAW_GOOGLE, client, max_depth=1, refresh=refresh, log=typer.echo)
    typer.echo(f"Страниц: {len(pages)}")


@corpus_app.command()
def build() -> None:
    """Очистить скачанные страницы и собрать data/corpus/google.json."""
    sections = build_google(load_pages(RAW_GOOGLE))
    if not sections:
        typer.echo("Нет скачанных страниц. Сначала: uv run clear2run corpus download")
        raise typer.Exit(code=1)
    save_sections(CORPUS_GOOGLE, sections)
    typer.echo(f"Разделов: {len(sections)}, файл: {CORPUS_GOOGLE}")
