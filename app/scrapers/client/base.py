from collections.abc import Callable
from typing import Any, ClassVar

from app.scrapers.client.constants import TIMEOUT
from app.scrapers.client.service import ScrapeClient


class BaseClient:
    """Клієнт одного оператора поверх спільного `ScrapeClient` (сесія, повтори, ліміти).
    `headers` — заголовки його JSON-запитів; сторінки й картинки йдуть із заголовками
    браузера.
    """

    headers: ClassVar[dict[str, str]] = {}

    def __init__(self, transport: ScrapeClient) -> None:
        self.transport = transport

    def api_headers(self, extra: dict[str, str] | None = None) -> dict[str, str] | None:
        return {**self.headers, **(extra or {})} or None

    async def get_page(self, url: str, marker: str) -> str:
        return await self.transport.get_page(url, marker)

    async def get_json(
        self,
        url: str,
        *,
        attempt_timeout: float = TIMEOUT,
        budget: float | None = None,
        headers: dict[str, str] | None = None,
    ) -> str:
        return await self.transport.get_json(
            url,
            attempt_timeout=attempt_timeout,
            budget=budget,
            headers=self.api_headers(headers),
        )

    async def post_json(
        self, url: str, data: dict[str, Any], headers: dict[str, str] | None = None
    ) -> str:
        return await self.transport.post_json(url, data, self.api_headers(headers))

    async def post_text(
        self,
        url: str,
        data: dict[str, Any],
        headers: dict[str, str] | None = None,
        *,
        is_valid: Callable[[str], bool],
    ) -> str:
        return await self.transport.post_text(url, data, headers, is_valid=is_valid)

    async def get_bytes(self, url: str, *, signature: bytes) -> bytes:
        return await self.transport.get_bytes(url, signature=signature)
