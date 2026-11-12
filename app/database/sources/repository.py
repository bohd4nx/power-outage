from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.sources.models import SourceRegion
from app.database.sources.schemas import StoredStatus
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
) -> None:
    """Успішна перевірка обриває серію невдач; остання помилка лишається як історія."""
    values = {"last_success_at": now, "consecutive_failures": 0}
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


async def list_statuses(
    session: AsyncSession, regions: Sequence[Region] = ()
) -> list[StoredStatus]:
    statement = select(
        SourceRegion.source,
        SourceRegion.region,
        SourceRegion.last_checked_at,
        SourceRegion.last_success_at,
        SourceRegion.consecutive_failures,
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
