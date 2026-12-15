import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.schedules import ScheduleSnapshot, list_current_snapshots
from app.database.sources import SourceRegion, list_notices
from app.regions import Region
from tests.support.database import add_notice, add_schedule
from tests.support.factories import make_schedule


async def test_a_region_is_stored_as_its_slug(session: AsyncSession) -> None:
    await add_schedule(session, make_schedule(Region.KYIV))

    slug = await session.scalar(text("SELECT region FROM schedule_snapshots"))

    assert slug == "kyiv"


async def test_a_snapshot_column_returns_a_region_member(
    session: AsyncSession,
) -> None:
    await add_schedule(session, make_schedule(Region.LVIV))

    region = await session.scalar(select(ScheduleSnapshot.region))

    assert region is Region.LVIV


async def test_a_status_column_returns_a_region_member(session: AsyncSession) -> None:
    await add_schedule(session, make_schedule(Region.LVIV))

    region = await session.scalar(select(SourceRegion.region))

    assert region is Region.LVIV


async def test_region_filters_accept_region_lists(session: AsyncSession) -> None:
    await add_schedule(session, make_schedule(Region.KYIV))
    await add_schedule(session, make_schedule(Region.LVIV))
    await add_notice(session, Region.KYIV)
    await add_notice(session, Region.LVIV)

    candidates = await list_current_snapshots(session, [Region.KYIV, Region.LVIV])
    notices = await list_notices(session, regions=[Region.LVIV])

    assert {row.region for row in candidates} == {Region.KYIV, Region.LVIV}
    assert [row.region for row in notices] == [Region.LVIV]


async def test_an_unknown_slug_cannot_be_written(session: AsyncSession) -> None:
    insert = (
        "INSERT INTO source_regions (source, region, last_checked_at, "
        "consecutive_failures) VALUES ('dtek', 'atlantis', now(), 0)"
    )

    with pytest.raises(IntegrityError, match="foreign key"):
        await session.execute(text(insert))
