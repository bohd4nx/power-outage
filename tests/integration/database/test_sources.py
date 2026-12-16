from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.database.sources import (
    SourceRegion,
    record_failure,
    record_success,
)
from app.regions import Region
from tests.support.constants import MOMENT
from tests.support.database import get_region_row


async def status(session: AsyncSession, source: str, region: Region) -> SourceRegion:
    found = await session.get(SourceRegion, (source, region), populate_existing=True)
    assert found is not None
    return found


class TestRecordCheckSuccess:
    async def test_creates_the_status_row(self, session: AsyncSession) -> None:
        moment = MOMENT

        await record_success(session, "dtek", Region.KYIV, moment)

        found = await status(session, "dtek", Region.KYIV)
        assert (found.last_checked_at, found.last_success_at) == (moment, moment)
        assert found.consecutive_failures == 0
        assert found.last_error is None

    async def test_resets_failures_but_keeps_the_last_error(
        self, session: AsyncSession
    ) -> None:
        moment = MOMENT
        await record_failure(session, "dtek", Region.KYIV, moment, "boom")
        await record_failure(session, "dtek", Region.KYIV, moment, "boom")

        await record_success(session, "dtek", Region.KYIV, moment)

        found = await status(session, "dtek", Region.KYIV)
        assert found.consecutive_failures == 0
        assert found.last_error == "boom"


class TestRecordCheckFailure:
    async def test_first_failure_has_no_success_time(
        self, session: AsyncSession
    ) -> None:
        moment = MOMENT

        await record_failure(session, "dtek", Region.KYIV, moment, "timeout")

        found = await status(session, "dtek", Region.KYIV)
        assert found.last_success_at is None
        assert (found.last_error_at, found.last_error) == (moment, "timeout")
        assert found.consecutive_failures == 1

    async def test_failures_accumulate(self, session: AsyncSession) -> None:
        moment = MOMENT
        for _ in range(3):
            await record_failure(session, "dtek", Region.KYIV, moment, "boom")

        found = await status(session, "dtek", Region.KYIV)

        assert found.consecutive_failures == 3

    async def test_does_not_touch_the_last_success(self, session: AsyncSession) -> None:
        success = MOMENT - timedelta(hours=1)
        failure = MOMENT
        await record_success(session, "dtek", Region.KYIV, success)

        await record_failure(session, "dtek", Region.KYIV, failure, "boom")

        found = await status(session, "dtek", Region.KYIV)
        assert found.last_success_at == success
        assert found.last_checked_at == failure

    async def test_pairs_are_counted_separately(self, session: AsyncSession) -> None:
        await record_failure(session, "dtek", Region.KYIV, MOMENT, "boom")

        await record_failure(session, "yasno", Region.KYIV, MOMENT, "boom")

        found = await status(session, "yasno", Region.KYIV)
        assert found.consecutive_failures == 1


class TestLastSuccessPerRegion:
    async def test_the_latest_success_is_found_across_sources(
        self, session: AsyncSession
    ) -> None:
        older = MOMENT - timedelta(hours=2)
        newer = MOMENT - timedelta(hours=1)
        await record_success(session, "dtek", Region.KYIV, older)
        await record_success(session, "yasno", Region.KYIV, newer)

        row = await get_region_row(session, Region.KYIV)

        assert (
            max(
                source.last_success_at
                for source in row.sources
                if source.last_success_at
            )
            == newer
        )

    async def test_a_region_with_only_failures_has_no_last_success(
        self, session: AsyncSession
    ) -> None:
        await record_failure(session, "dtek", Region.LVIV, MOMENT, "boom")

        row = await get_region_row(session, Region.LVIV)

        assert [source.last_success_at for source in row.sources] == [None]
