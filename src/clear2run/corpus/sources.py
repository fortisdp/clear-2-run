"""Откуда берём правила: стартовые страницы и какие ссылки считать правилами."""

import re
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit


@dataclass(frozen=True)
class Source:
    platform: str
    start_url: str
    page_pattern: re.Pattern[str]  # путь страницы с правилами на этом сайте
    query: str = ""  # что добавить к адресу, например язык

    def normalize(self, href: str, base_url: str) -> str | None:
        """Приводит ссылку к единому виду. None, если это не страница с правилами."""
        parts = urlsplit(urljoin(base_url, href))
        path = parts.path.rstrip("/")
        if parts.netloc != urlsplit(self.start_url).netloc or not self.page_pattern.fullmatch(path):
            return None
        return f"https://{parts.netloc}{path}{self.query}"

    def page_id(self, url: str) -> str:
        """Номер страницы из адреса, он же имя файла на диске."""
        match = self.page_pattern.fullmatch(urlsplit(url).path.rstrip("/"))
        return match.group(1)


GOOGLE = Source(
    platform="google",
    start_url="https://support.google.com/adspolicy/answer/6008942?hl=en",
    page_pattern=re.compile(r"/adspolicy/answer/(\d+)"),
    query="?hl=en",
)

# Meta здесь нет намеренно: robots.txt на transparency.meta.com запрещает автоматический сбор
# без письменного разрешения.
