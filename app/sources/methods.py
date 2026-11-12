from datetime import timedelta

from app.core import settings
from app.sources.constants import SOURCE_PRIORITY, STALE_AFTER_CYCLES


def stale_after() -> timedelta:
    """Область застаріла після стількох циклів збору без успішної перевірки."""
    return timedelta(seconds=settings.SCRAPE_INTERVAL_SECONDS * STALE_AFTER_CYCLES)


def source_rank(source: str) -> int:
    """Позиція в `SOURCE_PRIORITY`; чим менша, тим кращий пріоритет."""
    return (
        SOURCE_PRIORITY.index(source)
        if source in SOURCE_PRIORITY
        else len(SOURCE_PRIORITY)
    )
