from collections.abc import Sequence
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.schedules import ScheduleSnapshot
from app.database.sources import SourceRegion
from app.notices import Notice, NoticeFilters, NoticeKind, get_notices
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
from tests.support.constants import MOMENT
from tests.support.database import get_region_row
from tests.support.factories import cycle_counts, day_slots, make_schedule


def notice(region: Region = Region.KYIV) -> Notice:
    return Notice(
        region=region, kinds=[NoticeKind.SCHEDULED], text="Діють відключення."
    )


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
        stored = await sink().store("fake", Region.KYIV, ScrapeResult(notice=notice()))

        assert stored is None

    async def test_a_stored_schedule_is_served(self, session: AsyncSession) -> None:
        await sink().store("fake", Region.KYIV, ScrapeResult(schedule=make_schedule()))

        current = await get_current_snapshots(session, None, MOMENT)

        assert [found.source for found in current[Region.KYIV]] == ["fake"]

    async def test_stores_the_notice_and_the_success_with_the_schedule(
        self, session: AsyncSession
    ) -> None:
        result = ScrapeResult(schedule=make_schedule(), notice=notice())

        await sink().store("fake", Region.KYIV, result)

        found = await status(session, Region.KYIV)
        assert found.last_success_at == MOMENT
        assert len(await get_notices(session, NoticeFilters(), MOMENT)) == 1

    async def test_without_a_schedule_it_clears_the_notice_and_records_success(
        self, session: AsyncSession
    ) -> None:
        await sink().store("fake", Region.KYIV, ScrapeResult(notice=notice()))

        await sink().store("fake", Region.KYIV, ScrapeResult())

        assert await get_notices(session, NoticeFilters(), MOMENT) == []
        assert (await status(session, Region.KYIV)).last_success_at == MOMENT
        assert await snapshot_count(session) == 0

    async def test_a_withdrawn_visit_stores_the_flag_and_notice_and_hides_the_snapshot(
        self, session: AsyncSession
    ) -> None:
        await sink().store("fake", Region.KYIV, ScrapeResult(schedule=make_schedule()))

        stored = await sink().store(
            "fake", Region.KYIV, ScrapeResult(notice=notice(), withdrawn=True)
        )

        assert stored is None
        assert (await status(session, Region.KYIV)).schedule_withdrawn is True
        assert len(await get_notices(session, NoticeFilters(), MOMENT)) == 1
        assert await get_current_snapshots(session, None, MOMENT) == {}

    async def test_a_new_schedule_clears_the_withdrawal(
        self, session: AsyncSession
    ) -> None:
        await sink().store("fake", Region.KYIV, ScrapeResult(withdrawn=True))

        await sink().store("fake", Region.KYIV, ScrapeResult(schedule=make_schedule()))

        assert (await status(session, Region.KYIV)).schedule_withdrawn is False
        assert (
            len((await get_current_snapshots(session, None, MOMENT))[Region.KYIV]) == 1
        )

    async def test_an_unchanged_schedule_after_a_withdrawal_is_served_again(
        self, session: AsyncSession
    ) -> None:
        result = ScrapeResult(schedule=make_schedule())
        await sink().store("fake", Region.KYIV, result)
        await sink().store("fake", Region.KYIV, ScrapeResult(withdrawn=True))

        changed = await sink().store("fake", Region.KYIV, result)

        assert changed is False
        assert (
            len((await get_current_snapshots(session, None, MOMENT))[Region.KYIV]) == 1
        )

    async def test_is_atomic_when_the_notice_step_fails(
        self, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def broken(*_: Any, **__: Any) -> None:
            raise RuntimeError("notice step failed")

        monkeypatch.setattr("app.scrapers.runner.sink.sync_notice", broken)
        result = ScrapeResult(schedule=make_schedule(), notice=notice())

        with pytest.raises(RuntimeError, match="notice step failed"):
            await sink().store("fake", Region.KYIV, result)

        assert await snapshot_count(session) == 0
        assert await pair_rows(session) == 0

    async def test_a_failure_can_be_recorded_after_a_failed_store(
        self, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def broken(*_: Any, **__: Any) -> None:
            raise RuntimeError("notice step failed")

        monkeypatch.setattr("app.scrapers.runner.sink.sync_notice", broken)
        with pytest.raises(RuntimeError):
            await sink().store("fake", Region.KYIV, ScrapeResult(notice=notice()))

        await sink().fail("fake", Region.KYIV, "RuntimeError: notice step failed")

        found = await status(session, Region.KYIV)
        assert found.last_error == "RuntimeError: notice step failed"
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

    async def test_keeps_the_last_success_and_the_notice(
        self, session: AsyncSession
    ) -> None:
        await sink().store("fake", Region.KYIV, ScrapeResult(notice=notice()))

        await sink().fail("fake", Region.KYIV, "boom")

        found = await status(session, Region.KYIV)
        assert found.last_success_at == MOMENT
        assert found.notice_text == "Діють відключення."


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
    async def test_a_cycle_stores_the_schedule_notice_and_success(
        self, session: AsyncSession
    ) -> None:
        provider = ScriptedProvider(
            Region.KYIV, [ScrapeResult(schedule=make_schedule(), notice=notice())]
        )

        result = await scrape_all([provider], sink())

        current = await get_current_snapshots(session, None, MOMENT)
        assert cycle_counts(result) == (1, 0, 0, 0)
        assert list(current) == [Region.KYIV]
        assert len(await get_notices(session, NoticeFilters(), MOMENT)) == 1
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

    async def test_a_notice_disappearing_from_the_source_clears_the_stored_one(
        self, session: AsyncSession
    ) -> None:
        provider = ScriptedProvider(
            Region.KYIV,
            [
                ScrapeResult(schedule=make_schedule(), notice=notice()),
                ScrapeResult(schedule=make_schedule(), notice=None),
            ],
        )
        await scrape_all([provider], sink())

        await scrape_all([provider], sink())

        assert await get_notices(session, NoticeFilters(), MOMENT) == []
