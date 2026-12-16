import pytest
from sqlalchemy import select
from sqlalchemy.exc import InvalidRequestError
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.regions import RegionRow, list_regions
from app.regions import Region
from tests.support.database import add_schedule
from tests.support.factories import make_schedule


async def test_every_region_is_listed_with_names(session: AsyncSession) -> None:
    rows = await list_regions(session)

    assert {row.slug for row in rows} == set(Region)
    assert all(row.name_ua and row.name_en for row in rows)


async def test_the_slug_is_a_region_member(session: AsyncSession) -> None:
    rows = await list_regions(session)

    kyiv = next(row for row in rows if row.slug is Region.KYIV)
    assert (kyiv.name_ua, kyiv.name_en) == ("Київ", "Kyiv")


async def test_sources_are_loaded_for_every_region(session: AsyncSession) -> None:
    await add_schedule(session, make_schedule(Region.LVIV), source="dtek")
    await add_schedule(session, make_schedule(Region.LVIV), source="yasno")

    rows = {row.slug: row for row in await list_regions(session)}

    assert {source.source for source in rows[Region.LVIV].sources} == {"dtek", "yasno"}
    assert rows[Region.KYIV].sources == []


async def test_sources_are_not_loaded_lazily(session: AsyncSession) -> None:
    row = (await session.scalars(select(RegionRow))).first()

    assert row is not None
    with pytest.raises(InvalidRequestError, match="sources"):
        _ = row.sources
