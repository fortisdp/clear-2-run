"""Команды проекта. Запуск: uv run clear2run <команда>."""

from pathlib import Path
from typing import Annotated

import httpx
import typer

from clear2run.chunking import histogram, is_procedure, load_sections, make_chunks, save_chunks
from clear2run.config import Settings
from clear2run.corpus.clean import build_google, save_sections
from clear2run.corpus.download import HEADERS, crawl, load_pages
from clear2run.corpus.meta import build_meta, import_pages
from clear2run.corpus.sources import GOOGLE
from clear2run.doctor import run_checks

app = typer.Typer(no_args_is_help=True, help="Проверка рекламы по правилам Meta и Google Ads.")

corpus_app = typer.Typer(no_args_is_help=True, help="Сбор и очистка правил.")
app.add_typer(corpus_app, name="corpus")

RAW_GOOGLE = Path("data/raw/google")
RAW_META = Path("data/raw/meta")
CORPUS = Path("data/corpus")
CHUNKS = Path("data/chunks.jsonl")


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


@app.command()
def chunk() -> None:
    """Нарезать правила на чанки: data/chunks.jsonl и гистограмма длин."""
    files = sorted(CORPUS.glob("*.json"))
    if not files:
        typer.echo("Нет правил в data/corpus. Сначала запусти: uv run clear2run corpus build")
        raise typer.Exit(code=1)
    sections = [section for file in files for section in load_sections(file)]
    chunks = make_chunks(sections)
    save_chunks(CHUNKS, chunks)
    skipped = sum(is_procedure(section) for section in sections)
    typer.echo(f"Разделов: {len(sections)}, из них инструкций без правил: {skipped}")
    typer.echo(f"Чанков: {len(chunks)}, файл {CHUNKS}\n\nДлина в токенах:")
    typer.echo("\n".join(histogram(chunks)))


@corpus_app.command()
def download(
    refresh: bool = typer.Option(False, help="Скачать заново, даже если страница уже есть."),
) -> None:
    """Скачать страницы правил Google в data/raw."""
    with httpx.Client(headers=HEADERS, timeout=30, follow_redirects=True) as client:
        pages = crawl(GOOGLE, RAW_GOOGLE, client, max_depth=1, refresh=refresh, log=typer.echo)
    typer.echo(f"Страниц: {len(pages)}")


@corpus_app.command()
def import_meta(
    folder: Annotated[
        Path, typer.Argument(exists=True, file_okay=False, help="Папка со страницами Meta.")
    ],
) -> None:
    """Забрать страницы Meta, сохранённые в браузере, в data/raw/meta."""
    try:
        pages = import_pages(folder, RAW_META)
    except ValueError as error:
        typer.echo(f"Ошибка: {error}")
        raise typer.Exit(code=1) from error
    typer.echo(f"Страниц: {len(pages)}")


@corpus_app.command()
def build() -> None:
    """Очистить сохранённые страницы и собрать data/corpus/google.json и meta.json."""
    corpora = {
        "google": build_google(load_pages(RAW_GOOGLE)),
        "meta": build_meta(load_pages(RAW_META)),
    }
    for platform, sections in corpora.items():
        if not sections:
            typer.echo(f"{platform}: нет скачанных страниц, пропускаю")
            continue
        path = CORPUS / f"{platform}.json"
        save_sections(path, sections)
        typer.echo(f"{platform}: разделов {len(sections)}, файл {path}")
    if not any(corpora.values()):
        raise typer.Exit(code=1)
