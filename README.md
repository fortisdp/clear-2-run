# clear-2-run

RAG-сервис, который проверяет текст рекламного объявления по правилам Meta и Google Ads
и отвечает: пройдёт, рискованно или не пройдёт. К каждому ответу прилагается дословная цитата
и ссылка на пункт правил. Если подходящего правила в базе нет, сервис так и говорит.

**Статус:** собран корпус правил Google и Meta (итерация 1). Сама проверка объявлений ещё не написана.
План работ в [PLAN.md](PLAN.md), объяснение логики в [LOGIC.md](LOGIC.md).

## Запуск

Нужны [Docker Desktop](https://www.docker.com/products/docker-desktop/) и
[uv](https://docs.astral.sh/uv/getting-started/installation/). Python 3.12 uv скачает сам.

```bash
git clone https://github.com/fortisdp/clear-2-run.git
cd clear-2-run
cp .env.example .env          # затем впиши в .env свои ключи
docker compose up -d          # запустить Qdrant
uv run clear2run doctor       # проверить Qdrant и ключи
```

Если всё настроено, `doctor` покажет четыре строки `OK`. Он делает по одному крошечному
запросу к каждой модели, это стоит доли цента. Панель Qdrant: http://localhost:6333/dashboard

## Корпус правил

```bash
uv run clear2run corpus download              # скачать правила Google, около минуты
uv run clear2run corpus import-meta <папка>   # забрать страницы Meta, сохранённые в браузере
uv run clear2run corpus build                 # очистить и собрать data/corpus/*.json
```

Meta запрещает автоматический сбор, поэтому её страницы нужно сохранить вручную: откройте
[главную страницу правил](https://transparency.meta.com/en-gb/policies/ad-standards/) и нужные темы,
сохраните каждую в формате «Веб-страница, полностью» в одну папку.

## Чанки

```bash
uv run clear2run chunk   # нарезать правила в data/chunks.jsonl и показать длины
```

## Разработка

```bash
uv run pytest                 # тесты, без сети и ключей
uv run ruff check .           # поиск ошибок в коде
uv run ruff format .          # форматирование
```
