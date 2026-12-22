"""Команды проекта. Запуск: uv run clear2run <команда>."""

import typer

from clear2run.config import Settings
from clear2run.doctor import run_checks

app = typer.Typer(no_args_is_help=True, help="Проверка рекламы по правилам Meta и Google Ads.")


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
