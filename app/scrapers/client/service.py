import asyncio
from collections import defaultdict
from collections.abc import Awaitable, Callable
from http import HTTPStatus
from types import TracebackType
from typing import Any, Literal, Self
from urllib.parse import urlsplit

from curl_cffi import CurlOpt
from curl_cffi.requests import AsyncSession, Response
from curl_cffi.requests.exceptions import RequestException

from app.scrapers.client.constants import (
    ATTEMPTS,
    PER_HOST_REQUESTS,
    REQUEST_BUDGET,
    RETRY_STATUSES,
    TIMEOUT,
)
from app.scrapers.client.methods import (
    backoff_delay,
    ca_bundle,
    looks_like_json,
    retry_after_seconds,
    status_failure,
)
from app.scrapers.exceptions import (
    RetryError,
    SourceBlockedError,
    SourceUnavailableError,
)

Method = Literal["GET", "POST"]


class ScrapeClient:
    """HTTP-клієнт провайдерів: відбиток Chrome, повторні спроби з відступом."""

    def __init__(
        self, sleep: Callable[[float], Awaitable[None]] = asyncio.sleep
    ) -> None:
        self.sleep = sleep
        # Вбудований набір CA в curl_cffi не знає коренів Sectigo R46 та Certum:
        # Рівне й Запоріжжя без certifi падають на перевірці сертифіката, Чернігів — без
        # проміжного сертифіката, якого його сервер не віддає.
        self.session: AsyncSession[Response] = AsyncSession(
            impersonate="chrome",
            timeout=TIMEOUT,
            curl_options={CurlOpt.CAINFO: ca_bundle()},
        )
        self.hosts: defaultdict[str, asyncio.Semaphore] = defaultdict(
            lambda: asyncio.Semaphore(PER_HOST_REQUESTS)
        )

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.session.close()

    async def get_page(self, url: str, marker: str) -> str:
        """HTML-сторінка, що містить `marker`; у WAF-перевірки його немає."""
        return await self.request_text("GET", url, lambda html: marker in html)

    async def get_json(
        self,
        url: str,
        *,
        attempt_timeout: float = TIMEOUT,
        budget: float | None = None,
        headers: dict[str, str] | None = None,
    ) -> str:
        """`attempt_timeout` — одна спроба, `budget` — усі разом."""
        return await self.request_text(
            "GET",
            url,
            looks_like_json,
            budget=budget,
            timeout=attempt_timeout,
            headers=headers,
        )

    async def post_json(
        self, url: str, data: dict[str, Any], headers: dict[str, str] | None = None
    ) -> str:
        return await self.post_text(url, data, headers, is_valid=looks_like_json)

    async def post_text(
        self,
        url: str,
        data: dict[str, Any],
        headers: dict[str, str] | None = None,
        *,
        is_valid: Callable[[str], bool],
    ) -> str:
        """Сесія зберігає cookie попереднього GET."""
        return await self.request_text(
            "POST", url, is_valid, data=data, headers=headers
        )

    async def get_bytes(self, url: str, *, signature: bytes) -> bytes:
        """Тіло, що починається з `signature`; у WAF-перевірки його немає."""
        response = await self.request(
            "GET", url, lambda response: response.content.startswith(signature)
        )
        return bytes(response.content)

    async def request_text(
        self,
        method: Method,
        url: str,
        is_valid: Callable[[str], bool],
        budget: float | None = None,
        **options: Any,
    ) -> str:
        response = await self.request(
            method, url, lambda response: is_valid(response.text), budget, **options
        )
        return str(response.text)

    async def request(
        self,
        method: Method,
        url: str,
        accepts: Callable[[Response], bool],
        budget: float | None = None,
        **options: Any,
    ) -> Response:
        """Перша прийнятна відповідь; `ScrapeError`, коли всі спроби невдалі."""
        budget = REQUEST_BUDGET if budget is None else budget
        try:
            async with asyncio.timeout(budget):
                return await self.retrying(method, url, accepts, **options)
        except TimeoutError:
            raise SourceUnavailableError(f"{url}: no answer in {budget}s") from None

    async def retrying(
        self,
        method: Method,
        url: str,
        accepts: Callable[[Response], bool],
        **options: Any,
    ) -> Response:
        """Повторює запит із паузою, доки не вичерпаються спроби."""
        attempt = 0
        while True:
            attempt += 1
            try:
                return await self.fetch(method, url, accepts, **options)
            except RetryError as retry:
                if attempt == ATTEMPTS:
                    raise retry.failure from None
                await self.sleep(
                    backoff_delay(attempt) if retry.delay is None else retry.delay
                )

    async def fetch(
        self,
        method: Method,
        url: str,
        accepts: Callable[[Response], bool],
        **options: Any,
    ) -> Response:
        """Одна спроба: відповідь віддається, лише якщо її пропускає `accepts`."""
        try:
            # Місце вільне до відступу між спробами: той, хто чекає, нікого не блокує.
            async with self.hosts[urlsplit(url).netloc]:
                response = await self.session.request(method, url, **options)
        except RequestException as error:
            raise RetryError(SourceUnavailableError(f"{url}: {error}")) from error

        status = response.status_code
        if status == HTTPStatus.OK:
            if accepts(response):
                return response
            raise RetryError(
                SourceBlockedError(
                    f"{url}: expected content missing (WAF or changed layout?)"
                )
            )

        failure = status_failure(url, status)
        if status in RETRY_STATUSES:
            raise RetryError(failure, retry_after_seconds(response))
        raise failure
