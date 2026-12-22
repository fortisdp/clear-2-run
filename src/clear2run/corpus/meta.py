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
COMMUNITY_URL = re.compile(
    r"https://transparency\.meta\.com(?:/en-gb)?/policies/community-standards/([^/]+)/?"
)
COMMUNITY_ROOT = "https://transparency.meta.com/en-gb/policies/community-standards/"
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


def read_community_links(html: str) -> dict[str, str]:
    """Общие правила Meta, на которые ссылается главная: название в нижнем регистре -> адрес."""
    return {
        squash(link.get_text()).lower(): COMMUNITY_ROOT + match.group(1) + "/"
        for link in BeautifulSoup(html, "lxml").find_all("a", href=True)
        if (match := COMMUNITY_URL.fullmatch(link["href"]))
    }


def is_community_page(soup: BeautifulSoup) -> bool:
    """Одинаковые названия есть и в рекламных, и в общих правилах. Различаем по «крошкам» сверху."""
    nav = soup.find("h1").find_previous("nav")
    return nav is not None and any("/community-standards" in a["href"] for a in nav("a", href=True))


def import_pages(source: Path, folder: Path) -> list[RawPage]:
    """Переносит сохранённые в браузере страницы в data/raw/meta и находит их адреса."""
    files = [f for f in sorted(source.iterdir()) if f.suffix.lower() in {".html", ".htm"}]
    index = None
    policies = []
    for file in files:
        html = file.read_text(encoding="utf-8")
        soup = BeautifulSoup(html, "lxml")
        title = page_title(soup).lower()
        if not title:
            raise ValueError(
                f"в файле «{file.name}» нет текста правил. "
                "Сохрани страницу в формате «Веб-страница, полностью»"
            )
        saved_at = datetime.fromtimestamp(file.stat().st_mtime, UTC).isoformat(timespec="seconds")
        if title == INDEX_TITLE:
            index = RawPage(INDEX_ID, INDEX_URL, saved_at, html)
        else:
            policies.append((file.name, title, is_community_page(soup), saved_at, html))
    if index is None:
        raise ValueError(f"в папке нет главной страницы правил: {INDEX_URL}")

    ad_urls = {title: url for title, (_, _, url) in read_index(index.html).items()}
    community_urls = read_community_links(index.html)
    pages = [index]
    for file_name, title, is_community, saved_at, html in policies:
        url = (community_urls if is_community else ad_urls).get(title)
        if url is None:
            raise ValueError(f"не нашёл страницу «{file_name}» в списке правил на главной")
        root = COMMUNITY_ROOT if is_community else INDEX_URL
        slug = url.removeprefix(root).strip("/").replace("/", "-").lower()
        page_id = f"community-standards-{slug}" if is_community else slug
        pages.append(RawPage(page_id, url, saved_at, html))
    for page in pages:
        save_page(folder, page)
    return pages


class MetaBuilder(SectionBuilder):
    """На сайте Meta нет тегов заголовков внутри правил, узнаём их по устройству страницы.

    Заголовок лежит в div, где есть только текст, а обычный текст лежит в span.
    """

    topic_class: list[str] | None = None

    def __init__(self, page_title: str, bold_titles: bool = False) -> None:
        super().__init__(page_title)
        self.bold_titles = bold_titles  # в общих правилах подпункты названы жирным шрифтом

    def title_level(self, tag: Tag) -> int | None:
        if self.bold_titles and tag.name == "span":
            bold = tag.find("b")
            if bold is not None and squash(bold.get_text()) == squash(tag.get_text()):
                return 4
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
    is_community = page.url.startswith(COMMUNITY_ROOT)
    builder = MetaBuilder(title, bold_titles=is_community)
    builder.walk(content)
    builder.flush()
    if is_community:
        return [
            make_section("meta", community_path(path), text, page.url, page.fetched_at)
            for path, _, text in builder.sections
        ]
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


def community_path(path: list[str]) -> list[str]:
    """«Policy rationale» открывает страницу, но сами запреты к этому пояснению не относятся."""
    title, *rest = path
    if len(rest) > 1 and rest[0] == "Policy rationale":
        rest = rest[1:]
    return ["Meta", "Community Standards", title, *(part.rstrip(":") for part in rest)]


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
