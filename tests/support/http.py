from collections.abc import Callable, Mapping
from typing import Any

from app.scrapers import ScrapeClient
from app.scrapers.client import looks_like_json


class FakeHttp(ScrapeClient):
    """`ScrapeClient`, що відповідає з пам'яті: одне тіло на всі адреси або по одному на
    адресу. Як і справжній клієнт, відмовляється від тіла, яке відхилила б власна
    перевірка провайдера, тож фікстура, яку могла б пройти WAF-сторінка, тут теж
    провалюється.
    """

    def __init__(self, pages: Mapping[str, str] | str = "") -> None:
        self.pages = pages
        self.urls: list[str] = []
        self.headers: dict[str, dict[str, str] | None] = {}

    def body(self, url: str) -> str:
        self.urls.append(url)
        return self.pages if isinstance(self.pages, str) else self.pages[url]

    async def get_page(self, url: str, marker: str) -> str:
        body = self.body(url)
        assert marker in body, f"{url} would be rejected: no {marker!r}"
        return body

    async def get_json(
        self,
        url: str,
        *,
        attempt_timeout: float = 0,
        budget: float | None = None,
        headers: dict[str, str] | None = None,
    ) -> str:
        self.headers[url] = headers
        body = self.body(url)
        assert looks_like_json(body), f"{url} would be rejected: not JSON"
        return body


class ImageHttp(FakeHttp):
    """`FakeHttp`, що віддає ще й байти: адреса -> тіло."""

    def __init__(self, pages: Mapping[str, str], images: Mapping[str, bytes]) -> None:
        super().__init__(pages)
        self.images = images

    async def get_bytes(self, url: str, *, signature: bytes) -> bytes:
        self.urls.append(url)
        body = self.images[url]
        assert body.startswith(signature), f"{url} would be rejected: wrong signature"
        return body


class PostHttp(FakeHttp):
    """`FakeHttp`, що також відповідає на POST: `answers` зіставляє значення поля
    `seldate` форми з тілом (`"*"` — відповідь на будь-яке), а кожен POST
    записується в `posts`.
    """

    def __init__(
        self,
        answers: Mapping[str, str] | None = None,
        pages: Mapping[str, str] | str = "",
    ) -> None:
        super().__init__(pages)
        self.answers = answers or {}
        self.posts: list[tuple[str, dict[str, Any], dict[str, str] | None]] = []

    async def post_text(
        self,
        url: str,
        data: dict[str, Any],
        headers: dict[str, str] | None = None,
        *,
        is_valid: Callable[[str], bool],
    ) -> str:
        self.urls.append(url)
        self.posts.append((url, data, headers))
        body = self.answers.get(data.get("seldate", ""), self.answers.get("*", ""))
        assert is_valid(body), f"{url} would be rejected by its own check"
        return body
