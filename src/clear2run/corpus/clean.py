"""Превращает сырой HTML в список разделов: путь заголовков, текст, ссылка, дата."""

import hashlib
import json
import re
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from pathlib import Path

from bs4 import BeautifulSoup, NavigableString, Tag

from clear2run.corpus.download import RawPage
from clear2run.corpus.sources import GOOGLE

HEADINGS = {"h1": 1, "h2": 2, "h3": 3, "h4": 4, "h5": 5, "h6": 6}
BLOCKS = {
    "address",
    "article",
    "blockquote",
    "div",
    "dl",
    "hr",
    "ol",
    "p",
    "section",
    "table",
    "ul",
}
SKIP_TAGS = {"script", "style", "rw-smart-button"}

# У Google запрет часто показан только картинкой. Без пометки смысл пункта теряется.
ICON_MARKS = {
    "not supported": "[not allowed]",
    "not allowed": "[not allowed]",
    "red x mark": "[not allowed]",
    "no": "[not allowed]",
    "supported": "[allowed]",
    "yes": "[allowed]",
    "green checkmark, allowed": "[allowed]",
    "restricted": "[restricted]",
}

# Служебные разделы и фразы, в которых нет правил.
SKIP_SECTIONS = {"need help?", "related link", "related links"}
# Заголовок оглавления. Сразу за списком ссылок идут сами правила, поэтому раздел не пропускаем.
MENU_TITLES = {"on this page", "in this article"}
SKIP_TEXT = re.compile(
    r"^(On this page|Google provides translated versions of the Advertising Policies Help Center.*"
    r"|Select a location from the dropdown.*)$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Section:
    platform: str
    path: list[str]  # заголовки от общего к частному
    text: str
    url: str  # с якорем, если он есть на странице
    fetched_at: str
    content_hash: str


def squash(text: str) -> str:
    text = re.sub(r"\s+", " ", text.replace("\u200b", "")).strip()
    return re.sub(r" ([.,;:!?)])", r"\1", text)


def inline_text(node: Tag | NavigableString) -> str:
    """Текст узла без перевода строк; значки «можно/нельзя» заменены словами."""
    if isinstance(node, NavigableString):
        return str(node) if type(node) is NavigableString else ""  # пропускаем комментарии
    if node.name in SKIP_TAGS:
        return ""
    if node.name == "img":
        mark = ICON_MARKS.get(squash(node.get("alt") or "").lower())
        return f" {mark} " if mark else " "
    if node.name == "br":
        return " "
    inner = "".join(inline_text(child) for child in node.children)
    return f" {inner} " if node.name in BLOCKS or node.name == "li" else inner


def is_menu(tag: Tag) -> bool:
    """Оглавление: список, где каждый пункт только ссылка внутри этой же страницы."""
    items = tag.find_all("li")
    return bool(items) and all(
        (link := item.find("a", href=True)) is not None
        and link["href"].startswith("#")
        and squash(link.get_text()) == squash(item.get_text())
        for item in items
    )


def find_anchor(heading: Tag) -> str | None:
    for tag in [heading, *heading.find_all(True)]:
        if tag.get("id") or tag.get("name"):
            return tag.get("id") or tag.get("name")
    return None


class SectionBuilder:
    """Идёт по странице сверху вниз и раскладывает текст по текущему заголовку."""

    def __init__(self, page_title: str) -> None:
        self.stack: list[tuple[int, str, str | None]] = [(1, page_title, None)]
        self.floor = 1  # ниже этой глубины заголовки внутри раскрывающегося блока не снимаем
        self.lines: list[str] = []
        self.sections: list[tuple[list[str], str | None, str]] = []

    def title_level(self, tag: Tag) -> int | None:
        """Уровень заголовка или None, если это обычный текст."""
        return HEADINGS.get(tag.name)

    def is_block(self, tag: Tag) -> bool:
        return tag.name in BLOCKS

    def flush(self) -> None:
        path = [title for _, title, _ in self.stack]
        if self.lines and not any(title.lower() in SKIP_SECTIONS for title in path):
            anchor = next((a for _, _, a in reversed(self.stack) if a), None)
            self.sections.append((path, anchor, "\n".join(self.lines)))
        self.lines = []

    def add_line(self, text: str, prefix: str = "") -> None:
        text = squash(text)
        if text and not SKIP_TEXT.match(text):
            self.lines.append(prefix + text)

    def open_heading(self, tag: Tag, level: int) -> None:
        self.flush()
        while len(self.stack) > self.floor and self.stack[-1][0] >= level:
            self.stack.pop()
        self.stack.append((level, squash(inline_text(tag)), find_anchor(tag)))

    def walk_expandable(self, title: Tag, content: Tag) -> None:
        """Раскрывающийся блок: заголовок действует только на своё содержимое."""
        level = HEADINGS.get(title.name, 7)
        self.flush()
        if level < 7:
            while len(self.stack) > self.floor and self.stack[-1][0] >= level:
                self.stack.pop()
        saved_stack, saved_floor = list(self.stack), self.floor
        self.stack.append((level, squash(inline_text(title)), find_anchor(title)))
        self.floor = len(self.stack)
        self.walk(content)
        self.flush()
        self.stack, self.floor = saved_stack, saved_floor

    def walk_list(self, tag: Tag, depth: int) -> None:
        if is_menu(tag):
            return
        for child in tag.find_all(True, recursive=False):
            if child.name in {"ul", "ol"}:  # список прямо внутри списка, без своего пункта
                self.walk_list(child, depth + 1)
            elif child.name != "li":  # обёртка вокруг пунктов
                self.walk_list(child, depth)
            else:
                self.walk_item(child, depth)

    def walk_item(self, item: Tag, depth: int) -> None:
        nested = [n for n in item.find_all(["ul", "ol"]) if n.find_parent("li") is item]
        own_text = "".join(inline_text(c) for c in item.children if c not in nested)
        for inner in nested:
            if inner.parent is not item:  # вложенный список лежит глубже, например в blockquote
                own_text = own_text.replace(inline_text(inner), " ")
        self.add_line(own_text, "  " * depth + "- ")
        for inner in nested:
            self.walk_list(inner, depth + 1)

    def walk_table(self, tag: Tag) -> None:
        for row in tag.find_all("tr"):
            if row.find_parent("table") is not tag:
                continue
            cells = [cell_text(c) for c in row.find_all(["td", "th"], recursive=False)]
            if any(cells):
                self.add_line(" | ".join(cells))

    def walk(self, tag: Tag) -> None:
        inline: list[str] = []

        def end_paragraph() -> None:
            self.add_line("".join(inline))
            inline.clear()

        consumed: Tag | None = None
        for child in tag.children:
            if child is consumed:
                continue
            if not isinstance(child, Tag):
                inline.append(inline_text(child))
                continue
            content = child.find_next_sibling() if "zippy" in child.get("class", []) else None
            if content is not None:
                end_paragraph()
                self.walk_expandable(child, content)
                consumed = content
            elif (level := self.title_level(child)) is not None:
                end_paragraph()
                if squash(child.get_text()).lower() in MENU_TITLES:
                    continue
                self.open_heading(child, level)
            elif child.name in {"ul", "ol"}:
                end_paragraph()
                self.walk_list(child, 0)
            elif child.name == "table":
                end_paragraph()
                self.walk_table(child)
            elif self.is_block(child):
                end_paragraph()
                self.walk(child)
            else:
                inline.append(inline_text(child))
        end_paragraph()


def make_section(platform: str, path: list[str], text: str, url: str, fetched_at: str) -> Section:
    content_hash = hashlib.sha256(text.encode()).hexdigest()
    return Section(platform, path, text, url, fetched_at, content_hash)


def parse_google(page: RawPage) -> list[Section]:
    soup = BeautifulSoup(page.html, "lxml")
    title, content = soup.find("h1"), soup.select_one(".article-content-container")
    if title is None or content is None:
        raise ValueError(f"не нашёл текст правил на странице {page.url}: изменилась вёрстка?")
    builder = SectionBuilder(squash(title.get_text()))
    builder.walk(content)
    builder.flush()

    canonical = soup.find("link", rel="canonical")
    url = canonical["href"] if canonical else page.url
    return [
        make_section(
            "google",
            ["Google Ads", *path],
            text,
            f"{url}#{anchor}" if anchor else url,
            page.fetched_at,
        )
        for path, anchor, text in builder.sections
    ]


def build_google(pages: Iterable[RawPage]) -> list[Section]:
    """Все разделы, кроме обзорной страницы: она кратко повторяет остальные."""
    overview = GOOGLE.page_id(GOOGLE.start_url)
    return drop_duplicates(
        section for page in pages if page.page_id != overview for section in parse_google(page)
    )


def drop_duplicates(sections: Iterable[Section]) -> list[Section]:
    """Одна страница бывает доступна по двум адресам: оставляем один экземпляр раздела."""
    unique: dict[tuple, Section] = {}
    for section in sections:
        unique.setdefault((section.url, tuple(section.path), section.content_hash), section)
    return list(unique.values())


def cell_text(cell: Tag) -> str:
    """Ячейка таблицы одной строкой: абзацы и пункты списка через точку с запятой."""
    if cell.find(list(HEADINGS)):
        return squash(inline_text(cell))
    builder = SectionBuilder("")
    builder.walk(cell)
    return "; ".join(line.strip().removeprefix("- ") for line in builder.lines)


def save_sections(path: Path, sections: list[Section]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = [asdict(section) for section in sections]
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
