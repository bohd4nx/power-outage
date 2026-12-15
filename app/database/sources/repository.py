from collections.abc import Sequence
from datetime import date, datetime
from typing import Any

from sqlalchemy import case, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.sources.models import SourceRegion
from app.database.sources.schemas import StoredNotice, StoredStatus
from app.regions import Region


async def upsert_status(
    session: AsyncSession,
    source: str,
    region: Region,
    now: datetime,
    first: dict[str, Any],
    repeat: dict[str, Any],
) -> None:
    """Рядок стану пари (джерело, область): `first` пишеться, коли рядка ще немає, а
    `repeat` оновлює наявний; час перевірки в обох випадках `now`.
    """
    statement = insert(SourceRegion).values(
        source=source, region=region, last_checked_at=now, **first
    )
    await session.execute(
        statement.on_conflict_do_update(
            index_elements=[SourceRegion.source, SourceRegion.region],
            set_={"last_checked_at": now, **repeat},
        )
    )


async def record_success(
    session: AsyncSession,
    source: str,
    region: Region,
    now: datetime,
    withdrawn: bool = False,
) -> None:
    """Успішна перевірка обриває серію невдач; остання помилка лишається як історія.
    `withdrawn` виставляє або знімає ознаку знятого графіка.
    """
    values = {
        "last_success_at": now,
        "consecutive_failures": 0,
        "schedule_withdrawn": withdrawn,
    }
    await upsert_status(session, source, region, now, values, values)


async def record_failure(
    session: AsyncSession, source: str, region: Region, now: datetime, error: str
) -> None:
    """Невдала перевірка подовжує серію невдач; час останнього успіху лишається, бо за
    ним судять про свіжість.
    """
    failure = {"last_error_at": now, "last_error": error}
    await upsert_status(
        session,
        source,
        region,
        now,
        {**failure, "consecutive_failures": 1},
        {**failure, "consecutive_failures": SourceRegion.consecutive_failures + 1},
    )


async def upsert_notice(
    session: AsyncSession,
    *,
    source: str,
    region: Region,
    kinds: Sequence[str],
    text: str,
    content_hash: str,
    applies_on: date | None,
    now: datetime,
) -> None:
    """Зберігає оголошення джерела; `notice_first_seen_at` змінюється, лише коли
    змінюється формулювання.

    `applies_on` перезаписується щоразу: «сьогодні» завтра означає іншу добу. Стан
    перевірок не чіпається, а для нової пари рядок починається з нульової серії невдач.
    """
    statement = insert(SourceRegion).values(
        source=source,
        region=region,
        last_checked_at=now,
        consecutive_failures=0,
        notice_kinds=[str(kind) for kind in kinds],
        notice_text=text,
        notice_hash=content_hash,
        notice_applies_on=applies_on,
        notice_first_seen_at=now,
        notice_last_seen_at=now,
    )
    excluded = statement.excluded
    await session.execute(
        statement.on_conflict_do_update(
            index_elements=[SourceRegion.source, SourceRegion.region],
            set_={
                "notice_kinds": excluded.notice_kinds,
                "notice_text": excluded.notice_text,
                "notice_hash": excluded.notice_hash,
                "notice_applies_on": excluded.notice_applies_on,
                "notice_first_seen_at": case(
                    (
                        SourceRegion.notice_hash == excluded.notice_hash,
                        SourceRegion.notice_first_seen_at,
                    ),
                    else_=excluded.notice_first_seen_at,
                ),
                "notice_last_seen_at": excluded.notice_last_seen_at,
            },
        )
    )


async def clear_notice(session: AsyncSession, source: str, region: Region) -> None:
    await session.execute(
        update(SourceRegion)
        .where(SourceRegion.source == source, SourceRegion.region == region)
        .values(
            notice_kinds=None,
            notice_text=None,
            notice_hash=None,
            notice_applies_on=None,
            notice_first_seen_at=None,
            notice_last_seen_at=None,
        )
    )


async def list_notices(
    session: AsyncSession,
    regions: Sequence[Region] = (),
    kinds: Sequence[str] = (),
    seen_since: datetime | None = None,
) -> list[StoredNotice]:
    """Оголошення; порожні `regions` і `kinds` означають усі, `seen_since` лишає ті,
    які джерело ще показувало на цей момент.
    """
    statement = (
        select(
            SourceRegion.source,
            SourceRegion.region,
            SourceRegion.notice_kinds.label("kinds"),
            SourceRegion.notice_text.label("text"),
            SourceRegion.notice_applies_on.label("applies_on"),
            SourceRegion.notice_first_seen_at.label("first_seen_at"),
        )
        .where(SourceRegion.notice_text.is_not(None))
        .order_by(SourceRegion.region, SourceRegion.source)
    )
    if seen_since:
        statement = statement.where(SourceRegion.notice_last_seen_at >= seen_since)
    if regions:
        statement = statement.where(SourceRegion.region.in_(regions))
    if kinds:
        statement = statement.where(
            SourceRegion.notice_kinds.overlap([str(kind) for kind in kinds])
        )
    rows = (await session.execute(statement)).mappings()
    return [StoredNotice.model_validate(dict(row)) for row in rows]


async def list_statuses(
    session: AsyncSession, regions: Sequence[Region] = ()
) -> list[StoredStatus]:
    statement = select(
        SourceRegion.source,
        SourceRegion.region,
        SourceRegion.last_checked_at,
        SourceRegion.last_success_at,
        SourceRegion.consecutive_failures,
        SourceRegion.schedule_withdrawn,
    ).order_by(SourceRegion.region, SourceRegion.source)
    if regions:
        statement = statement.where(SourceRegion.region.in_(regions))
    rows = (await session.execute(statement)).mappings()
    return [StoredStatus.model_validate(dict(row)) for row in rows]


async def latest_check(session: AsyncSession) -> datetime | None:
    """Момент найновішої перевірки будь-якого джерела; None, поки воркер нічого не
    перевіряв.
    """
    return await session.scalar(select(func.max(SourceRegion.last_checked_at)))
