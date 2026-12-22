"""Режет разделы правил на чанки: куски текста, которые ищем и цитируем."""

import json
import math
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from pathlib import Path

from clear2run.corpus.clean import Section

MAX_TOKENS = 500
MARKS = ("[not allowed]", "[allowed]", "[restricted]")  # наши пометки вместо иконок сайта

# Инструкции «как исправить и обжаловать»: в них нет правил о том, что можно и нельзя.
PROCEDURE = re.compile(
    r"^(options? to fix|options? \d+:|how to fix|how to apply|appeal |edit your ads? to comply"
    r"|troubleshoot|about policy violations|what can i do about policy violations)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Chunk:
    id: str  # раздел и номер куска в нём
    section_id: str  # не меняется, если поменять размер чанка: на него ссылается золотой набор
    platform: str
    path: list[str]
    text: str  # дословный текст, отсюда берутся цитаты
    search_text: str  # путь заголовков и текст: по этому ищем
    url: str
    fetched_at: str
    tokens: int


def count_tokens(text: str) -> int:
    """Оценка: в английском тексте токен занимает примерно 4 символа."""
    return math.ceil(len(text) / 4)


def is_procedure(section: Section) -> bool:
    return any(PROCEDURE.match(title) for title in section.path)


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def assign_ids(sections: Iterable[Section]) -> list[tuple[str, Section]]:
    """Читаемый id из пути заголовков. Одинаковые пути получают номер: -2, -3."""
    seen: Counter[str] = Counter()
    result = []
    for section in sections:
        section_id = "/".join([section.platform, *map(slugify, section.path[1:])])
        seen[section_id] += 1
        if seen[section_id] > 1:
            section_id = f"{section_id}-{seen[section_id]}"
        result.append((section_id, section))
    return result


def find_parents(lines: list[str]) -> list[list[int]]:
    """Для каждой строки номера строк, без которых она теряет смысл.

    Это вводная фраза перед списком («Ads can't:»), пункты уровнем выше и шапка таблицы.
    """
    parents = []
    lead: list[int] = []  # вводная фраза и правило над ней
    header: int | None = None  # шапка текущей таблицы
    open_items: list[tuple[int, int]] = []  # (отступ, номер строки)
    for number, line in enumerate(lines):
        is_item = line.lstrip().startswith("- ")
        is_row = " | " in line and not is_item
        if is_item:
            indent = len(line) - len(line.lstrip())
            open_items = [item for item in open_items if item[0] < indent]
            parents.append(lead + [item[1] for item in open_items])
            open_items.append((indent, number))
            header = None
        elif is_row:
            parents.append([] if header is None else [header])
            header = number if header is None else header
            lead, open_items = [], []
        else:
            # «[not allowed] Hacking» → «Examples:» → примеры: примерам нужны обе строки.
            follows_rule = number > 0 and lines[number - 1].startswith(MARKS)
            is_lead = line.endswith(":") or line.startswith(MARKS)
            above = [number - 1] if is_lead and follows_rule and not line.startswith(MARKS) else []
            parents.append(above)
            lead = [*above, number] if is_lead else []
            header, open_items = None, []
    return parents


def split_text(text: str, max_tokens: int = MAX_TOKENS) -> list[str]:
    """Режет только между строками. В начало нового куска повторяет вводную фразу."""
    total = count_tokens(text)
    if total <= max_tokens:
        return [text]
    lines = text.split("\n")
    parents = find_parents(lines)
    planned = math.ceil(total / max_tokens)
    target = total / planned  # режем на равные куски, чтобы последний не вышел крошечным

    def size(numbers: list[int]) -> int:
        return count_tokens("\n".join(lines[n] for n in numbers))

    chunks: list[list[int]] = []
    current: list[int] = []
    for number in range(len(lines)):
        too_long = size([*current, number]) > max_tokens
        enough = size(current) >= target and len(chunks) < planned - 1
        if current and (too_long or enough):
            # Вводную фразу без её списка в конце куска не оставляем: она уедет в следующий.
            while current and current[-1] in parents[number]:
                current.pop()
            if current:
                chunks.append(current)
            current = list(parents[number])
        current.append(number)
    chunks.append(current)
    return ["\n".join(lines[n] for n in chunk) for chunk in chunks]


def make_chunks(sections: Iterable[Section], max_tokens: int = MAX_TOKENS) -> list[Chunk]:
    chunks = []
    for section_id, section in assign_ids(sections):
        if is_procedure(section):
            continue
        heading = " › ".join(section.path)
        for number, text in enumerate(split_text(section.text, max_tokens), start=1):
            search_text = f"{heading}\n{text}"
            chunks.append(
                Chunk(
                    id=f"{section_id}#{number}",
                    section_id=section_id,
                    platform=section.platform,
                    path=section.path,
                    text=text,
                    search_text=search_text,
                    url=section.url,
                    fetched_at=section.fetched_at,
                    tokens=count_tokens(search_text),
                )
            )
    return chunks


def load_sections(path: Path) -> list[Section]:
    return [Section(**item) for item in json.loads(path.read_text(encoding="utf-8"))]


def save_chunks(path: Path, chunks: Iterable[Chunk]) -> None:
    lines = [json.dumps(asdict(chunk), ensure_ascii=False) for chunk in chunks]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def histogram(chunks: list[Chunk], step: int = 100) -> list[str]:
    """Гистограмма длин для терминала: одна строка на каждые step токенов."""
    counts = Counter(chunk.tokens // step for chunk in chunks)
    widest = max(counts.values())
    return [
        f"{bucket * step:>4}–{(bucket + 1) * step - 1:<4} {counts[bucket]:>4} "
        + "█" * math.ceil(counts[bucket] / widest * 40)
        for bucket in range(max(counts) + 1)
    ]
