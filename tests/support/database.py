from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.database.regions import RegionRow, list_regions
from app.database.sources import record_success
from app.regions import Region
from app.schedules import RegionSchedule, ingest
from tests.support.constants import MOMENT
from tests.support.factories import day_slots, make_schedule


async def add_schedule(
    session: AsyncSession,
    schedule: RegionSchedule,
    source: str = "dtek",
    checked_at: datetime | None = None,
) -> None:
    """Зберігає графік тим самим `ingest`, що й воркер, і фіксує успішну перевірку
    джерела (`checked_at`, за замовчуванням — зараз).
    """
    await ingest(session, source, schedule)
    await record_success(session, source, schedule.region, checked_at or MOMENT)
    await session.commit()


async def get_region_row(session: AsyncSession, region: Region) -> RegionRow:
    """Рядок області з уже завантаженими джерелами."""
    return next(row for row in await list_regions(session) if row.slug is region)


async def add_history(
    session: AsyncSession,
    count: int,
    source: str = "dtek",
    region: Region = Region.KYIV,
) -> None:
    """`count` різних знімків пари (кожен з іншою чергою, тож `ingest` їх не склеює)."""
    for index in range(count):
        queue = f"{index // 10 + 1}.{index % 10}"
        await ingest(session, source, make_schedule(region, {queue: day_slots((2, 4))}))
    await session.commit()
