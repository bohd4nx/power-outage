import random

from curl_cffi.requests import Response

from app.scrapers.client.constants import BACKOFF_BASE, BACKOFF_MAX, BLOCKED_STATUSES
from app.scrapers.exceptions import (
    ScrapeError,
    SourceBlockedError,
    SourceUnavailableError,
)


def looks_like_json(text: str) -> bool:
    return text.lstrip().startswith(("[", "{"))


def backoff_delay(attempt: int) -> float:
    delay = min(BACKOFF_BASE * (1 << (attempt - 1)), BACKOFF_MAX)
    return delay * random.uniform(0.5, 1.0)  # noqa: S311 - jitter, not security


def status_failure(url: str, status: int) -> ScrapeError:
    error_type = (
        SourceBlockedError if status in BLOCKED_STATUSES else SourceUnavailableError
    )
    return error_type(f"{url}: HTTP {status}")


def retry_after_seconds(response: Response) -> float | None:
    """Затримка з `Retry-After` з обмеженням; дата HTTP ігнорується."""
    value = response.headers.get("Retry-After") or ""
    return (
        min(float(value), BACKOFF_MAX) if value.isascii() and value.isdigit() else None
    )
