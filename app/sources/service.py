from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.database.sources import (
    StoredStatus,
    latest_check,
    list_statuses,
    record_failure,
    record_success,
)
from app.regions import Region
from app.sources.constants import HEALTH_ORDER, MAX_ERROR_LENGTH
from app.sources.enums import SourceHealth, SourceSort
from app.sources.methods import stale_after
from app.sources.schemas import SourceFilters, SourceStatus


async def report_check(
    session: AsyncSession,
    source: str,
    region: Region,
    moment: datetime,
    error: str | None = None,
    withdrawn: bool = False,
) -> None:
    """Фіксує перевірку джерела; `error` — None після успішної (довгий текст помилки
    обрізається до безпечної довжини). `withdrawn` значущий лише для успішної: невдача
    ознаку не змінює. Коміт за викликачем.
    """
    if error is None:
        await record_success(session, source, region, moment, withdrawn)
    else:
        await record_failure(session, source, region, moment, error[:MAX_ERROR_LENGTH])


def health_of(row: StoredStatus, moment: datetime) -> SourceHealth:
    if row.last_success_at is None or moment - row.last_success_at > stale_after():
        return SourceHealth.STALE
    return SourceHealth.FAILING if row.consecutive_failures else SourceHealth.OK


async def get_sources(
    session: AsyncSession, filters: SourceFilters, moment: datetime
) -> list[SourceStatus]:
    rows = await list_statuses(session, filters.region)
    sources = [
        SourceStatus(**row.model_dump(), status=health_of(row, moment)) for row in rows
    ]
    return sorted(sources, key=lambda source: sort_key(source, filters.sort))


def sort_key(source: SourceStatus, sort: SourceSort) -> tuple[object, ...]:
    by_region = (source.region.value, source.source)
    if sort is SourceSort.SOURCE:
        return (source.source, source.region.value)
    if sort is SourceSort.STATUS:
        return (HEALTH_ORDER[source.status], *by_region)
    if sort is SourceSort.LAST_SUCCESS_AT:
        stamp = source.last_success_at
        return (stamp is not None, stamp.timestamp() if stamp else 0.0, *by_region)
    return by_region


async def worker_is_alive(session: AsyncSession, moment: datetime) -> bool:
    """Воркер працює, коли будь-яке джерело перевірялося в межах `stale_after`; поки
    перевірок немає зовсім (свіжий запуск), вважається, що так.
    """
    latest = await latest_check(session)
    return latest is None or moment - latest <= stale_after()
