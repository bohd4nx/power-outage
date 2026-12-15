from collections.abc import Sequence
from datetime import date, datetime
from typing import Any

from sqlalchemy import ScalarSelect, delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.database.schedules.models import ScheduleSnapshot
from app.database.schedules.schemas import CurrentSnapshot
from app.database.sources import SourceRegion
from app.regions import Region


async def lock_source_region(
    session: AsyncSession, source: str, region: Region
) -> None:
    """Блокує пару (джерело, область) до кінця транзакції: два воркери, що перекрилися,
    не запишуть той самий знімок двічі.
    """
    key = func.hashtext(f"{source}/{region.value}")
    await session.execute(select(func.pg_advisory_xact_lock(key)))


def add_snapshot(
    session: AsyncSession,
    *,
    source: str,
    region: Region,
    content_hash: str,
    data: dict[str, Any],
    updated_at: datetime,
    last_day: date,
) -> None:
    """Додає знімок до сесії; коміт за сервісом."""
    session.add(
        ScheduleSnapshot(
            source=source,
            region=region,
            content_hash=content_hash,
            data=data,
            source_updated_at=updated_at,
            last_day=last_day,
        )
    )


async def delete_old_snapshots(session: AsyncSession, keep: int) -> int:
    """Лишає по `keep` найновіших знімків пари; повертає, скільки видалено."""
    ranked = select(
        ScheduleSnapshot.id,
        func.row_number()
        .over(
            partition_by=(ScheduleSnapshot.source, ScheduleSnapshot.region),
            order_by=ScheduleSnapshot.id.desc(),
        )
        .label("position"),
    ).subquery()
    statement = (
        delete(ScheduleSnapshot)
        .where(
            ScheduleSnapshot.id.in_(select(ranked.c.id).where(ranked.c.position > keep))
        )
        .returning(ScheduleSnapshot.id)
    )
    return len((await session.execute(statement)).all())


async def get_latest_content_hash(
    session: AsyncSession, source: str, region: Region
) -> str | None:
    """Хеш найновішого знімка пари (джерело, область) без завантаження слотів."""
    statement = (
        select(ScheduleSnapshot.content_hash)
        .where(ScheduleSnapshot.source == source, ScheduleSnapshot.region == region)
        .order_by(ScheduleSnapshot.id.desc())
        .limit(1)
    )
    return await session.scalar(statement)


async def get_latest_days(
    session: AsyncSession, source: str, region: Region
) -> dict[str, Any] | None:
    """Доби найновішого знімка пари (джерело, область)."""
    statement = (
        select(ScheduleSnapshot.data)
        .where(ScheduleSnapshot.source == source, ScheduleSnapshot.region == region)
        .order_by(ScheduleSnapshot.id.desc())
        .limit(1)
    )
    return await session.scalar(statement)


def newest_snapshot_id() -> ScalarSelect[int]:
    """Id найновішого знімка пари з `SourceRegion`: один пошук за індексом."""
    probe = aliased(ScheduleSnapshot)
    return (
        select(probe.id)
        .where(probe.source == SourceRegion.source, probe.region == SourceRegion.region)
        .order_by(probe.id.desc())
        .limit(1)
        .scalar_subquery()
    )


async def list_current_snapshots(
    session: AsyncSession,
    regions: Sequence[Region] | None = None,
    servable_from: date | None = None,
) -> list[CurrentSnapshot]:
    """Найновіший знімок кожної пари (джерело, область) без слотів; із `servable_from`
    пропускає ті, що вже не сягають цієї доби.
    """
    statement = (
        select(
            ScheduleSnapshot.id.label("snapshot_id"),
            ScheduleSnapshot.source,
            ScheduleSnapshot.region,
            ScheduleSnapshot.content_hash,
            ScheduleSnapshot.source_updated_at.label("updated_at"),
            SourceRegion.last_success_at.label("checked_at"),
        )
        .select_from(SourceRegion)
        .join(ScheduleSnapshot, ScheduleSnapshot.id == newest_snapshot_id())
        .where(SourceRegion.schedule_withdrawn.is_(False))
    )
    if regions:
        statement = statement.where(SourceRegion.region.in_(regions))
    if servable_from is not None:
        statement = statement.where(ScheduleSnapshot.last_day >= servable_from)
    return [CurrentSnapshot(*row) for row in await session.execute(statement)]


async def list_snapshots_by_ids(
    session: AsyncSession, ids: Sequence[int]
) -> Sequence[ScheduleSnapshot]:
    statement = select(ScheduleSnapshot).where(ScheduleSnapshot.id.in_(ids))
    return (await session.scalars(statement)).all()
