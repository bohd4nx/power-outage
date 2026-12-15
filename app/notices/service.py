from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.database.sources import clear_notice, list_notices, upsert_notice
from app.notices.constants import SEVERITY
from app.notices.enums import NoticeKind, NoticeSort
from app.notices.schemas import Notice, NoticeFilters, NoticeResponse
from app.regions import Region
from app.sources import stale_after
from app.utils.dates import kyiv_date


async def sync_notice(
    session: AsyncSession,
    source: str,
    region: Region,
    notice: Notice | None,
    moment: datetime,
) -> None:
    """Приводить збережене оголошення до того, що джерело показує зараз: відсутнє очищає
    його.
    """
    if notice is None:
        await clear_notice(session, source, region)
    else:
        await upsert_notice(
            session,
            source=source,
            region=region,
            kinds=notice.kinds,
            text=notice.text,
            content_hash=notice.fingerprint(),
            applies_on=notice.applies_on,
            now=moment,
        )


async def get_notices(
    session: AsyncSession, filters: NoticeFilters, moment: datetime
) -> list[NoticeResponse]:
    """Чинні оголошення в порядку `filters.sort`.

    Оголошення, чиє джерело не відповідало довше за `stale_after`, пропускається: графік
    можна повертати як останній відомий, але «діють екстрені відключення» не має жити
    довше за джерело, яке це сказало. Так само пропускається оголошення про минулу добу:
    оператори лишають вчорашнє вікно на сайті, доки не змінять його.
    """
    rows = await list_notices(
        session,
        filters.region,
        filters.kind,
        moment - stale_after(),
    )
    today = kyiv_date(moment)
    notices = [
        NoticeResponse(
            region=row.region,
            kinds=[NoticeKind(kind) for kind in row.kinds],
            text=row.text,
            since=row.first_seen_at,
        )
        for row in rows
        if row.applies_on is None or row.applies_on >= today
    ]
    return sorted(notices, key=lambda notice: sort_key(notice, filters.sort))


def sort_key(notice: NoticeResponse, sort: NoticeSort) -> tuple[object, ...]:
    severity = min(SEVERITY[kind] for kind in notice.kinds)
    if sort is NoticeSort.REGION:
        return (notice.region.value, severity)
    if sort is NoticeSort.SINCE:
        return (-notice.since.timestamp(), notice.region.value)
    return (severity, notice.region.value)
