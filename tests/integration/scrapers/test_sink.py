from collections.abc import Sequence
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.schedules import ScheduleSnapshot
from app.database.sources import SourceRegion
from app.regions import Region
from app.schedules import ScheduleFilters, find_schedules, get_current_snapshots
from app.schedules.constants import SNAPSHOTS_KEPT
from app.scrapers import (
    DatabaseSink,
    ParseError,
    ScrapeResult,
    SourceUnavailableError,
    scrape_all,
)
from app.sources import report_check
from tests.support.constants import MOMENT
from tests.support.database import get_region_row
from tests.support.factories import cycle_counts, day_slots, make_schedule


class ScriptedProvider:
    """Відповідає по черзі тим, що задано: результатом чи винятком."""

    source = "fake"

    def __init__(
        self, region: Region, script: Sequence[ScrapeResult | Exception]
    ) -> None:
        self.regions = (region,)
        self.script: list[ScrapeResult | Exception] = list(script)

    async def scrape(self, region: Region) -> ScrapeResult:
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        return step


async def status(session: AsyncSession, region: Region) -> SourceRegion:
    found = await session.get(SourceRegion, ("fake", region), populate_existing=True)
    assert found is not None
    return found


def sink() -> DatabaseSink:
    return DatabaseSink(clock=lambda: MOMENT)


async def pair_rows(session: AsyncSession) -> int:
    return await session.scalar(select(func.count()).select_from(SourceRegion)) or 0


async def snapshot_count(session: AsyncSession) -> int:
    return await session.scalar(select(func.count(ScheduleSnapshot.id))) or 0


class TestStore:
    async def test_reports_whether_the_schedule_changed(self) -> None:
        result = ScrapeResult(schedule=make_schedule())

        first = await sink().store("fake", Region.KYIV, result)
        again = await sink().store("fake", Region.KYIV, result)

        assert (first, again) == (True, False)

    async def test_an_undated_result_repeating_the_previous_day_is_not_stored(
        self,
    ) -> None:
        yesterday = make_schedule(day=MOMENT.date() - timedelta(days=1))
        today = make_schedule(day=MOMENT.date())
        await sink().store("fake", Region.KYIV, ScrapeResult(schedule=yesterday))

        stored = await sink().store(
            "fake", Region.KYIV, ScrapeResult(schedule=today, dated=False)
        )

        assert stored is False

    async def test_returns_none_when_the_source_publishes_no_schedule(self) -> None:
        stored = await sink().store("fake", Region.KYIV, ScrapeResult())

        assert stored is None

    async def test_a_stored_schedule_is_served(self, session: AsyncSession) -> None:
        await sink().store("fake", Region.KYIV, ScrapeResult(schedule=make_schedule()))

        current = await get_current_snapshots(session, None, MOMENT)

        assert [found.source for found in current[Region.KYIV]] == ["fake"]

    async def test_stores_the_success_with_the_schedule(
        self, session: AsyncSession
    ) -> None:
        await sink().store("fake", Region.KYIV, ScrapeResult(schedule=make_schedule()))

        assert (await status(session, Region.KYIV)).last_success_at == MOMENT
        assert await snapshot_count(session) == 1

    async def test_without_a_schedule_it_records_success(
        self, session: AsyncSession
    ) -> None:
        await sink().store("fake", Region.KYIV, ScrapeResult())

        assert (await status(session, Region.KYIV)).last_success_at == MOMENT
        assert await snapshot_count(session) == 0

    async def test_is_atomic_when_recording_the_check_fails(
        self, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def broken(*_: Any, **__: Any) -> None:
            raise RuntimeError("check step failed")

        monkeypatch.setattr("app.scrapers.runner.sink.report_check", broken)
        result = ScrapeResult(schedule=make_schedule())

        with pytest.raises(RuntimeError, match="check step failed"):
            await sink().store("fake", Region.KYIV, result)

        assert await snapshot_count(session) == 0
        assert await pair_rows(session) == 0

    async def test_a_failure_can_be_recorded_after_a_failed_store(
        self, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def broken(session: AsyncSession, *args: Any) -> None:
            if len(args) < 4:
                raise RuntimeError("check step failed")
            await report_check(session, *args)

        monkeypatch.setattr("app.scrapers.runner.sink.report_check", broken)
        with pytest.raises(RuntimeError):
            await sink().store("fake", Region.KYIV, ScrapeResult())

        await sink().fail("fake", Region.KYIV, "RuntimeError: check step failed")

        found = await status(session, Region.KYIV)
        assert found.last_error == "RuntimeError: check step failed"
        assert found.consecutive_failures == 1


class TestFail:
    async def test_records_the_error_without_a_success(
        self, session: AsyncSession
    ) -> None:
        await sink().fail("fake", Region.KYIV, "ParseError: bad page")

        found = await status(session, Region.KYIV)
        assert found.last_error == "ParseError: bad page"
        assert found.last_success_at is None
        assert found.consecutive_failures == 1

    async def test_keeps_the_last_success(self, session: AsyncSession) -> None:
        await sink().store("fake", Region.KYIV, ScrapeResult())

        await sink().fail("fake", Region.KYIV, "boom")

        found = await status(session, Region.KYIV)
        assert found.last_success_at == MOMENT


class TestPrune:
    async def test_removes_history_beyond_the_kept_snapshots(
        self, session: AsyncSession
    ) -> None:
        for index in range(SNAPSHOTS_KEPT + 3):
            queue = f"{index // 10 + 1}.{index % 10}"
            schedule = make_schedule(queues={queue: day_slots((2, 4))})
            await sink().store("fake", Region.KYIV, ScrapeResult(schedule=schedule))

        removed = await sink().prune()

        assert removed == 3
        assert await snapshot_count(session) == SNAPSHOTS_KEPT

    async def test_removes_nothing_from_a_short_history(self) -> None:
        await sink().store("fake", Region.KYIV, ScrapeResult(schedule=make_schedule()))

        assert await sink().prune() == 0


class TestScrapeAllWithDatabase:
    async def test_a_cycle_stores_the_schedule_and_success(
        self, session: AsyncSession
    ) -> None:
        provider = ScriptedProvider(
            Region.KYIV, [ScrapeResult(schedule=make_schedule())]
        )

        result = await scrape_all([provider], sink())

        current = await get_current_snapshots(session, None, MOMENT)
        assert cycle_counts(result) == (1, 0, 0, 0)
        assert list(current) == [Region.KYIV]
        assert (await status(session, Region.KYIV)).consecutive_failures == 0

    async def test_an_unchanged_schedule_is_not_stored_twice(
        self, session: AsyncSession
    ) -> None:
        results = [ScrapeResult(schedule=make_schedule()) for _ in range(2)]
        provider = ScriptedProvider(Region.KYIV, results)
        await scrape_all([provider], sink())
        provider.script = list(results[1:])

        second = await scrape_all([provider], sink())

        assert cycle_counts(second) == (0, 1, 0, 0)

    async def test_a_failing_provider_keeps_the_previous_snapshot(
        self, session: AsyncSession
    ) -> None:
        schedule = make_schedule(queues={"1.1": day_slots((2, 4))})
        provider = ScriptedProvider(
            Region.KYIV,
            [
                ScrapeResult(schedule=schedule),
                ParseError("layout changed"),
            ],
        )
        await scrape_all([provider], sink())
        success = (await status(session, Region.KYIV)).last_success_at

        result = await scrape_all([provider], sink())

        current = await get_current_snapshots(session, None, MOMENT)
        (served,) = await find_schedules(session, ScheduleFilters(), current, MOMENT)
        found = await status(session, Region.KYIV)
        assert cycle_counts(result) == (0, 0, 0, 1)
        assert served.days[next(iter(served.days))] == {"1.1": day_slots((2, 4))}
        assert found.last_error == "ParseError: layout changed"
        assert found.consecutive_failures == 1
        assert found.last_success_at == success

    async def test_an_unreachable_source_is_recorded_as_a_failure(
        self, session: AsyncSession
    ) -> None:
        provider = ScriptedProvider(Region.KYIV, [SourceUnavailableError("503")])

        result = await scrape_all([provider], sink())

        assert cycle_counts(result) == (0, 0, 0, 1)
        assert (await status(session, Region.KYIV)).last_error == (
            "SourceUnavailableError: 503"
        )

    async def test_a_source_publishing_nothing_is_a_successful_empty_check(
        self, session: AsyncSession
    ) -> None:
        provider = ScriptedProvider(Region.KYIV, [ScrapeResult()])

        result = await scrape_all([provider], sink())

        assert cycle_counts(result) == (0, 0, 1, 0)
        assert await get_current_snapshots(session, None, MOMENT) == {}
        (source,) = (await get_region_row(session, Region.KYIV)).sources
        assert source.last_success_at is not None
        assert source.last_success_at == MOMENT
