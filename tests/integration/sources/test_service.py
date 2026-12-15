from sqlalchemy.ext.asyncio import AsyncSession

from app.database.sources import SourceRegion
from app.regions import Region
from app.sources import report_check
from app.sources.constants import MAX_ERROR_LENGTH
from tests.support.constants import MOMENT
from tests.support.database import get_region_row


async def status(session: AsyncSession, source: str, region: Region) -> SourceRegion:
    found = await session.get(SourceRegion, (source, region), populate_existing=True)
    assert found is not None
    return found


async def test_no_error_is_a_success(session: AsyncSession) -> None:
    await report_check(session, "dtek", Region.KYIV, MOMENT)

    found = await status(session, "dtek", Region.KYIV)
    assert found.last_success_at == MOMENT
    assert found.consecutive_failures == 0


async def test_an_error_is_a_failure_that_counts(
    session: AsyncSession,
) -> None:
    await report_check(session, "dtek", Region.KYIV, MOMENT, "first")

    await report_check(session, "dtek", Region.KYIV, MOMENT, "second")

    found = await status(session, "dtek", Region.KYIV)
    assert (found.last_error, found.consecutive_failures) == ("second", 2)


async def test_a_long_error_is_truncated(session: AsyncSession) -> None:
    await report_check(
        session, "dtek", Region.KYIV, MOMENT, "x" * (MAX_ERROR_LENGTH * 3)
    )

    found = await status(session, "dtek", Region.KYIV)

    assert found.last_error == "x" * MAX_ERROR_LENGTH


async def test_an_error_at_the_limit_is_kept_whole(session: AsyncSession) -> None:
    await report_check(session, "dtek", Region.KYIV, MOMENT, "x" * MAX_ERROR_LENGTH)

    found = await status(session, "dtek", Region.KYIV)

    assert found.last_error == "x" * MAX_ERROR_LENGTH


async def test_a_failure_does_not_erase_the_last_success(
    session: AsyncSession,
) -> None:
    await report_check(session, "dtek", Region.KYIV, MOMENT)
    success = (await status(session, "dtek", Region.KYIV)).last_success_at

    await report_check(session, "dtek", Region.KYIV, MOMENT, "boom")

    assert (await status(session, "dtek", Region.KYIV)).last_success_at == success


async def test_a_failed_region_has_no_last_success(session: AsyncSession) -> None:
    await report_check(session, "dtek", Region.LVIV, MOMENT, "boom")

    row = await get_region_row(session, Region.LVIV)

    assert [source.last_success_at for source in row.sources] == [None]


async def test_the_check_is_left_to_the_caller_to_commit(
    session: AsyncSession,
) -> None:
    await report_check(session, "dtek", Region.KYIV, MOMENT)

    await session.rollback()

    assert (await get_region_row(session, Region.KYIV)).sources == []


async def test_withdrawal_is_set_by_a_check_and_cleared_by_the_next_plain_one(
    session: AsyncSession,
) -> None:
    await report_check(session, "dtek", Region.KYIV, MOMENT, withdrawn=True)
    assert (await status(session, "dtek", Region.KYIV)).schedule_withdrawn is True

    await report_check(session, "dtek", Region.KYIV, MOMENT)

    assert (await status(session, "dtek", Region.KYIV)).schedule_withdrawn is False


async def test_a_failed_check_leaves_the_withdrawal_alone(
    session: AsyncSession,
) -> None:
    await report_check(session, "dtek", Region.KYIV, MOMENT, withdrawn=True)

    await report_check(session, "dtek", Region.KYIV, MOMENT, "boom")

    assert (await status(session, "dtek", Region.KYIV)).schedule_withdrawn is True
