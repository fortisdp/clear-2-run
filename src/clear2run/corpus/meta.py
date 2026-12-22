"""Правила Meta: страницы сохранены вручную в браузере, здесь только импорт и очистка.

Скачивать их программой нельзя: robots.txt на transparency.meta.com запрещает
автоматический сбор без письменного разрешения.
"""

import re
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path

from bs4 import BeautifulSoup, NavigableString, Tag

from clear2run.corpus.clean import BLOCKS, Section, SectionBuilder, make_section, squash
from clear2run.corpus.download import RawPage, save_page

POLICY_URL = re.compile(r"https://transparency\.meta\.com(?:/en-gb)?/policies/ad-standards/(.+?)/?")
INDEX_ID = "index"
INDEX_URL = "https://transparency.meta.com/en-gb/policies/ad-standards/"
EXAMPLE_MARKS = {"✅": "[allowed]", "❌": "[not allowed]"}
INDEX_TITLE = "introduction to the advertising standards"


def page_title(soup: BeautifulSoup) -> str:
    title = soup.find("h1")
    return squash(title.get_text()) if title else ""


def read_index(html: str) -> dict[str, tuple[str, str, str]]:
    """Темы с главной страницы: название в нижнем регистре -> (название, краткий текст, адрес)."""
    topics = {}
    for link in BeautifulSoup(html, "lxml").find_all("a", href=POLICY_URL):
        if squash(link.get_text()) != "Learn more":
            continue
        body = link.parent
        while squash(body.get_text()) == "Learn more":  # обёртки вокруг самой ссылки
            body = body.parent
        while body.find_previous_sibling() is None:  # обёртки вокруг текста правила
            body = body.parent
        title = body.find_previous_sibling()
        slug = POLICY_URL.fullmatch(link["href"]).group(1)
        link.extract()
        builder = MetaBuilder("")
        builder.walk(body)
        name = squash(title.get_text())
        topics[name.lower()] = (name, "\n".join(builder.lines), INDEX_URL + slug + "/")
    return topics


def import_pages(source: Path, folder: Path) -> list[RawPage]:
    """Переносит сохранённые в браузере страницы в data/raw/meta и находит их адреса."""
    files = [f for f in sorted(source.iterdir()) if f.suffix.lower() in {".html", ".htm"}]
    html_by_title = {}
    for file in files:
        html = file.read_text(encoding="utf-8")
        title = page_title(BeautifulSoup(html, "lxml"))
        if not title:
            raise ValueError(
                f"в файле «{file.name}» нет текста правил. "
                "Сохрани страницу в формате «Веб-страница, полностью»"
            )
        saved_at = datetime.fromtimestamp(file.stat().st_mtime, UTC).isoformat(timespec="seconds")
        html_by_title[title.lower()] = (file.name, html, saved_at)

    if INDEX_TITLE not in html_by_title:
        raise ValueError(f"в папке нет главной страницы правил: {INDEX_URL}")
    _, index_html, index_saved_at = html_by_title.pop(INDEX_TITLE)
    pages = [RawPage(INDEX_ID, INDEX_URL, index_saved_at, index_html)]
    topics = read_index(index_html)
    for title, (file_name, html, saved_at) in html_by_title.items():
        if title not in topics:
            raise ValueError(f"не нашёл страницу «{file_name}» в списке правил на главной")
        url = topics[title][2]
        page_id = url.removeprefix(INDEX_URL).strip("/").replace("/", "-").lower()
        pages.append(RawPage(page_id, url, saved_at, html))
    for page in pages:
        save_page(folder, page)
    return pages


class MetaBuilder(SectionBuilder):
    """На сайте Meta нет тегов заголовков внутри правил, узнаём их по устройству страницы.

    Заголовок лежит в div, где есть только текст, а обычный текст лежит в span.
    """

    topic_class: list[str] | None = None

    def title_level(self, tag: Tag) -> int | None:
        only_text = not tag.find(True) and squash(tag.get_text())
        if not only_text:
            return None
        if tag.name == "span":
            return 4 if only_text.isupper() and len(only_text) > 2 else None
        if tag.name != "div" or tag.find_parent("span"):
            return None
        # Первый заголовок на странице всегда тема, остальные того же вида тоже темы.
        if self.topic_class is None:
            self.topic_class = tag.get("class", [])
        return 2 if tag.get("class", []) == self.topic_class else 3

    def is_block(self, tag: Tag) -> bool:
        if tag.name != "span":
            return tag.name in BLOCKS
        if tag.find(list(BLOCKS)):
            return True
        # Соседние span — отдельные абзацы, если между ними нет голого текста и ссылок.
        return not any(
            child.name == "a" if isinstance(child, Tag) else self._has_text(child)
            for child in tag.parent.children
        )

    @staticmethod
    def _has_text(node: NavigableString) -> bool:
        return type(node) is NavigableString and bool(node.strip())


def parse_examples(main: Tag, title: str) -> list[tuple[list[str], str]]:
    """Примеры «так можно» и «так нельзя». Они лежат под правилами, отдельно от них."""
    builder = MetaBuilder(title)
    builder.walk(main)
    builder.flush()
    result = []
    for path, _, text in builder.sections:
        lines = []
        for line in text.split("\n"):
            for symbol, mark in EXAMPLE_MARKS.items():
                if line.startswith(symbol):
                    lines.append(f"{mark} {line.removeprefix(symbol).strip()}")
        if lines:  # остальное на странице вокруг правил — меню и подвал сайта
            result.append(([title, "Examples", path[-1].capitalize()], "\n".join(lines)))
    return result


def parse_meta(page: RawPage) -> list[Section]:
    soup = BeautifulSoup(page.html, "lxml")
    title, content = page_title(soup), soup.find(id="Today-tabpanel")
    if not title or content is None:
        raise ValueError(f"не нашёл текст правил на странице {page.url}: изменилась вёрстка?")
    builder = MetaBuilder(title)
    builder.walk(content)
    builder.flush()
    sections = []
    for path, _, text in builder.sections:
        if len(path) > 1 and path[1].lower() == title.lower():
            path = [title, *path[2:]]  # тема повторяет название страницы
        sections.append(make_section("meta", ["Meta", *path], text, page.url, page.fetched_at))
    main = content.find_parent("main")
    content.extract()
    for path, text in parse_examples(main, title):
        sections.append(make_section("meta", ["Meta", *path], text, page.url, page.fetched_at))
    return sections


def build_meta(pages: Iterable[RawPage]) -> list[Section]:
    """Подробные страницы, а для остальных тем краткие правила с главной."""
    by_id = {page.page_id: page for page in pages}
    index = by_id.pop(INDEX_ID, None)
    if index is None:
        return []
    sections = [section for page in by_id.values() for section in parse_meta(page)]
    detailed = {page.url for page in by_id.values()}
    for name, text, url in read_index(index.html).values():
        if url not in detailed:
            sections.append(make_section("meta", ["Meta", name], text, url, index.fetched_at))
    return sections
