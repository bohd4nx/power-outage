from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.database.regions import RegionRow, list_regions
from app.database.schedules import (
    CurrentSnapshot,
    add_snapshot,
    delete_old_snapshots,
    get_latest_content_hash,
    get_latest_days,
    list_current_snapshots,
    list_snapshots_by_ids,
    lock_source_region,
)
from app.regions import (
    Region,
    RegionFilters,
    RegionInfo,
    RegionName,
    build_regions,
)
from app.schedules.constants import SNAPSHOTS_KEPT
from app.schedules.methods import (
    build_response,
    day_window,
    narrow_queues,
    queue_outlook,
    queue_sort_key,
    rank_snapshots,
    require_days,
    require_queues,
    require_served,
    serve_days,
)
from app.schedules.schemas import (
    QueueOutlook,
    RegionQueues,
    RegionSchedule,
    RegionScheduleResponse,
    ScheduleFilters,
)
from app.sources import stale_after


async def ingest(
    session: AsyncSession,
    source: str,
    schedule: RegionSchedule,
    *,
    dated: bool = True,
    partial: bool = False,
) -> bool:
    """Додає знімок, якщо графік змінився; повертає, чи додано. Коміт за викликачем.

    `dated=False`: джерело не називає доби, тож графік, що слово в слово повторює
    попередній знімок, лишається вчорашнім і не записується. `partial=True`: джерело
    показує одну добу за раз, тож сусідня доба попереднього знімка лишається.
    """
    await lock_source_region(session, source, schedule.region)
    if partial:
        schedule = await with_previous_days(session, source, schedule)
    fingerprint = schedule.fingerprint()
    days = schedule.model_dump(mode="json")["days"]
    if await get_latest_content_hash(session, source, schedule.region) == fingerprint:
        return False
    if not dated and await repeats_latest_days(session, source, schedule.region, days):
        return False

    add_snapshot(
        session,
        source=source,
        region=schedule.region,
        content_hash=fingerprint,
        data=days,
        updated_at=schedule.updated_at,
        last_day=max(schedule.days),
    )
    return True


async def with_previous_days(
    session: AsyncSession, source: str, schedule: RegionSchedule
) -> RegionSchedule:
    """Додає з попереднього знімка доби, яких у новому немає, не старші за добу перед
    першою новою.
    """
    latest = await get_latest_days(session, source, schedule.region)
    if latest is None:
        return schedule
    oldest = min(schedule.days) - timedelta(days=1)
    kept = {
        day: queues
        for key, queues in latest.items()
        if (day := date.fromisoformat(key)) >= oldest
    }
    return schedule.model_copy(
        update={"days": dict(sorted((kept | schedule.days).items()))}
    )


async def repeats_latest_days(
    session: AsyncSession, source: str, region: Region, days: dict[str, Any]
) -> bool:
    """Чи слоти збігаються з найновішим знімком, не зважаючи на дати."""
    latest = await get_latest_days(session, source, region)
    return latest is not None and list(latest.values()) == list(days.values())


async def prune_history(session: AsyncSession) -> int:
    """Видаляє знімки понад `SNAPSHOTS_KEPT`; повертає скільки. Коміт за викликачем."""
    return await delete_old_snapshots(session, SNAPSHOTS_KEPT)


async def get_current_snapshots(
    session: AsyncSession, regions: Sequence[Region] | None, moment: datetime
) -> dict[Region, list[CurrentSnapshot]]:
    """Поточні знімки провайдерів кожної області, найкращі першими, без слотів."""
    found: dict[Region, list[CurrentSnapshot]] = defaultdict(list)
    for snapshot in await list_current_snapshots(session, regions, moment.date()):
        found[snapshot.region].append(snapshot)
    return {
        region: rank_snapshots(snapshots, moment) for region, snapshots in found.items()
    }


def latest_checks(
    rows: Sequence[RegionRow], best: Mapping[Region, CurrentSnapshot]
) -> dict[Region, datetime]:
    """Область із джерелом показує перевірку свого найкращого знімка, решта —
    останню успішну перевірку будь-якого джерела.
    """
    return {
        **{
            row.slug: max(checks)
            for row in rows
            if (
                checks := [
                    source.last_success_at
                    for source in row.sources
                    if source.last_success_at
                ]
            )
        },
        **{
            region: found.checked_at
            for region, found in best.items()
            if found.checked_at
        },
    }


async def get_regions(
    session: AsyncSession, moment: datetime, filters: RegionFilters | None = None
) -> list[RegionInfo]:
    current = await get_current_snapshots(session, None, moment)
    best = {region: snapshots[0] for region, snapshots in current.items()}
    rows = await list_regions(session)
    return build_regions(
        {row.slug: RegionName(row.name_ua, row.name_en) for row in rows},
        {region: found.updated_at for region, found in best.items()},
        latest_checks(rows, best),
        {
            region: [found.source for found in snapshots]
            for region, snapshots in current.items()
        },
        moment,
        stale_after(),
        filters,
    )


async def load_schedules(
    session: AsyncSession, current: Mapping[Region, Sequence[CurrentSnapshot]]
) -> dict[int, RegionSchedule]:
    """Завантажує графіки одним запитом і віддає їх за id знімка."""
    ids = [
        snapshot.snapshot_id for snapshots in current.values() for snapshot in snapshots
    ]
    rows = await list_snapshots_by_ids(session, ids) if ids else []
    return {
        row.id: RegionSchedule.model_validate(
            {
                "region": row.region,
                "updated_at": row.source_updated_at,
                "days": row.data,
            }
        )
        for row in rows
    }


async def find_schedules(
    session: AsyncSession,
    filters: ScheduleFilters,
    current: Mapping[Region, Sequence[CurrentSnapshot]],
    moment: datetime,
) -> list[RegionScheduleResponse]:
    """Піднімає `ScheduleNotFoundError`, якщо чогось із запиту бракує."""
    day = moment.date()
    served = serve_days(
        current,
        await load_schedules(session, current),
        day_window(day, filters.date),
        day_window(day),
    )

    require_days(served, filters.region)
    if filters.queue:
        served = narrow_queues(served, filters.queue)
        require_queues(served, filters.region, filters.queue)

    return [
        build_response(region, providers, moment)
        for region, providers in served.items()
    ]


async def get_region_schedule(
    session: AsyncSession, region: Region, moment: datetime, queue: str | None = None
) -> RegionScheduleResponse:
    """Піднімає `ScheduleNotFoundError`, якщо області чи черги немає."""
    filters = ScheduleFilters(region=[region], queue=[queue] if queue else [])
    current = await get_current_snapshots(session, [region], moment)
    require_served(current, [region])
    best = {region: current[region][:1]}
    (schedule,) = await find_schedules(session, filters, best, moment)
    return schedule


async def list_region_queues(
    session: AsyncSession, region: Region, moment: datetime
) -> RegionQueues:
    schedule = await get_region_schedule(session, region, moment)
    queues = {queue for slots in schedule.days.values() for queue in slots}
    return RegionQueues(
        region=region,
        source=schedule.source,
        queues=sorted(queues, key=queue_sort_key),
    )


async def get_queue_outlook(
    session: AsyncSession, region: Region, queue: str, moment: datetime
) -> QueueOutlook:
    schedule = await get_region_schedule(session, region, moment, queue)
    return queue_outlook(
        region,
        queue,
        schedule.source,
        schedule.status,
        {day: slots[queue] for day, slots in schedule.days.items()},
        moment,
    )
