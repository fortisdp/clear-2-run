"""Скачивает страницы правил и хранит сырой HTML на диске."""

import json
import time
from collections import deque
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

import httpx
from bs4 import BeautifulSoup

from clear2run.corpus.sources import Source

HEADERS = {"User-Agent": "clear-2-run/0.1", "Accept-Language": "en"}


@dataclass(frozen=True)
class RawPage:
    page_id: str
    url: str
    fetched_at: str  # дата и время скачивания, UTC
    html: str


def save_page(folder: Path, page: RawPage) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    meta = asdict(page)
    (folder / f"{page.page_id}.html").write_text(meta.pop("html"), encoding="utf-8")
    (folder / f"{page.page_id}.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")


def load_page(folder: Path, page_id: str) -> RawPage | None:
    meta_path = folder / f"{page_id}.json"
    if not meta_path.exists():
        return None
    html = (folder / f"{page_id}.html").read_text(encoding="utf-8")
    return RawPage(html=html, **json.loads(meta_path.read_text(encoding="utf-8")))


def load_pages(folder: Path) -> Iterator[RawPage]:
    for meta_path in sorted(folder.glob("*.json")):
        page = load_page(folder, meta_path.stem)
        if page is not None:
            yield page


def find_policy_links(source: Source, page: RawPage) -> list[str]:
    links = []
    for tag in BeautifulSoup(page.html, "lxml").find_all("a", href=True):
        url = source.normalize(tag["href"], page.url)
        if url and url not in links:
            links.append(url)
    return links


def crawl(
    source: Source,
    folder: Path,
    client: httpx.Client,
    *,
    max_depth: int = 2,
    delay: float = 1.0,
    refresh: bool = False,
    log: Callable[[str], None] = print,
) -> list[RawPage]:
    """Обходит правила от стартовой страницы по ссылкам не глубже max_depth.

    Уже скачанные страницы берёт с диска, если не указан refresh.
    """
    start = source.normalize(source.start_url, source.start_url)
    queue = deque([(start, 0)])
    seen = {start}
    pages = []
    while queue:
        url, depth = queue.popleft()
        page = None if refresh else load_page(folder, source.page_id(url))
        if page is None:
            response = client.get(url)
            time.sleep(delay)  # не нагружаем чужой сайт
            if response.is_error:
                log(f"пропуск, ошибка {response.status_code}: {url}")
                continue
            fetched_at = datetime.now(UTC).isoformat(timespec="seconds")
            page = RawPage(source.page_id(url), url, fetched_at, response.text)
            save_page(folder, page)
            log(f"скачано: {url}")
        pages.append(page)
        if depth < max_depth:
            for link in find_policy_links(source, page):
                if link not in seen:
                    seen.add(link)
                    queue.append((link, depth + 1))
    return pages
