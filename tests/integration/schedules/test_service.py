from datetime import datetime, time, timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.regions import Freshness, Region, RegionFilters
from app.schedules import (
    SLOTS_PER_DAY,
    Day,
    NoDaysError,
    Power,
    QueueNotFoundError,
    RegionDaysNotFoundError,
    RegionNotFoundError,
    ScheduleFilters,
    find_schedules,
    get_current_snapshots,
    get_queue_outlook,
    get_regions,
    list_region_queues,
)
from app.schedules.service import get_region_schedule
from app.sources import report_check, stale_after
from app.utils.dates import TIMEZONE
from tests.support.constants import DAY, MOMENT
from tests.support.database import add_schedule
from tests.support.factories import OFF, ON, UNKNOWN, day_slots, make_schedule

TOMORROW = DAY + timedelta(days=1)


class TestGetCurrent:
    async def test_is_empty_without_snapshots(self, session: AsyncSession) -> None:
        assert await get_current_snapshots(session, None, MOMENT) == {}

    async def test_uses_the_newest_snapshot_of_a_source(
        self, session: AsyncSession
    ) -> None:
        await add_schedule(session, make_schedule(queues={"1.1": day_slots((1, 2))}))
        newest = make_schedule(queues={"1.1": day_slots((3, 4))})
        await add_schedule(session, newest)

        current = await get_current_snapshots(session, None, MOMENT)

        (snapshot,) = current[Region.KYIV]
        assert snapshot.content_hash == newest.fingerprint()

    async def test_a_fresh_source_ranks_above_a_stale_one_of_higher_priority(
        self, session: AsyncSession
    ) -> None:
        await add_schedule(
            session,
            make_schedule(),
            source="dtek",
            checked_at=MOMENT - stale_after() * 2,
        )
        await add_schedule(session, make_schedule(), source="yasno")

        current = await get_current_snapshots(session, None, MOMENT)

        assert [found.source for found in current[Region.KYIV]] == ["yasno", "dtek"]

    async def test_fresh_sources_follow_source_priority(
        self, session: AsyncSession
    ) -> None:
        await add_schedule(session, make_schedule(), source="other")
        await add_schedule(session, make_schedule(), source="yasno")
        await add_schedule(session, make_schedule(), source="dtek")

        current = await get_current_snapshots(session, None, MOMENT)

        assert [found.source for found in current[Region.KYIV]] == [
            "dtek",
            "yasno",
            "other",
        ]

    async def test_sources_of_equal_rank_put_the_newer_snapshot_first(
        self, session: AsyncSession
    ) -> None:
        await add_schedule(session, make_schedule(), source="alpha")
        await add_schedule(session, make_schedule(), source="beta")

        current = await get_current_snapshots(session, None, MOMENT)

        assert [found.source for found in current[Region.KYIV]] == ["beta", "alpha"]

    async def test_filters_by_regions(self, session: AsyncSession) -> None:
        await add_schedule(session, make_schedule(Region.KYIV))
        await add_schedule(session, make_schedule(Region.LVIV))

        current = await get_current_snapshots(session, [Region.LVIV], MOMENT)

        assert list(current) == [Region.LVIV]

    async def test_drops_snapshots_that_end_before_today(
        self, session: AsyncSession
    ) -> None:
        yesterday = DAY - timedelta(days=1)
        await add_schedule(session, make_schedule(Region.KYIV, day=yesterday))
        await add_schedule(session, make_schedule(Region.LVIV, day=DAY))

        current = await get_current_snapshots(session, None, MOMENT)

        assert list(current) == [Region.LVIV]


class TestFindSchedules:
    async def test_returns_today_and_tomorrow_of_a_region(
        self, session: AsyncSession
    ) -> None:
        days = {DAY: {"1.1": day_slots((2, 4))}, TOMORROW: {"1.1": day_slots()}}
        await add_schedule(session, make_schedule(days=days))
        current = await get_current_snapshots(session, None, MOMENT)

        (found,) = await find_schedules(session, ScheduleFilters(), current, MOMENT)

        assert found.region is Region.KYIV
        assert found.days == days
        assert found.status is Freshness.FRESH
        assert found.alternatives == []

    async def test_an_unpublished_tomorrow_is_all_zeros(
        self, session: AsyncSession
    ) -> None:
        await add_schedule(session, make_schedule(queues={"1.1": day_slots((2, 4))}))
        current = await get_current_snapshots(session, None, MOMENT)

        (found,) = await find_schedules(session, ScheduleFilters(), current, MOMENT)

        assert found.days[TOMORROW] == {"1.1": UNKNOWN * SLOTS_PER_DAY}

    async def test_only_the_requested_day_is_returned(
        self, session: AsyncSession
    ) -> None:
        await add_schedule(session, make_schedule())
        current = await get_current_snapshots(session, None, MOMENT)

        (found,) = await find_schedules(
            session, ScheduleFilters(date=Day.TOMORROW), current, MOMENT
        )

        assert list(found.days) == [TOMORROW]

    async def test_past_days_are_not_returned(self, session: AsyncSession) -> None:
        yesterday = DAY - timedelta(days=1)
        days = {yesterday: {"1.1": day_slots()}, DAY: {"1.1": day_slots((2, 4))}}
        await add_schedule(session, make_schedule(days=days))
        current = await get_current_snapshots(session, None, MOMENT)

        (found,) = await find_schedules(session, ScheduleFilters(), current, MOMENT)

        assert yesterday not in found.days

    async def test_other_providers_come_as_alternatives(
        self, session: AsyncSession
    ) -> None:
        await add_schedule(
            session, make_schedule(queues={"1.1": day_slots((2, 4))}), source="dtek"
        )
        await add_schedule(
            session, make_schedule(queues={"1.1": day_slots((3, 5))}), source="yasno"
        )
        current = await get_current_snapshots(session, None, MOMENT)

        (found,) = await find_schedules(session, ScheduleFilters(), current, MOMENT)

        assert found.source == "dtek"
        assert [alternative.source for alternative in found.alternatives] == ["yasno"]
        assert found.alternatives[0].days[DAY] == {"1.1": day_slots((3, 5))}

    async def test_a_stale_best_provider_is_reported_stale(
        self, session: AsyncSession
    ) -> None:
        await add_schedule(
            session, make_schedule(), checked_at=MOMENT - stale_after() * 2
        )
        current = await get_current_snapshots(session, None, MOMENT)

        (found,) = await find_schedules(session, ScheduleFilters(), current, MOMENT)

        assert found.status is Freshness.STALE

    async def test_narrows_to_the_requested_queues(self, session: AsyncSession) -> None:
        queues = {"1.1": day_slots((2, 4)), "1.2": day_slots(), "2.1": day_slots()}
        await add_schedule(session, make_schedule(queues=queues))
        current = await get_current_snapshots(session, None, MOMENT)
        filters = ScheduleFilters(region=[Region.KYIV], queue=["1.2"])

        (found,) = await find_schedules(session, filters, current, MOMENT)

        assert {name for slots in found.days.values() for name in slots} == {"1.2"}

    async def test_results_are_ordered_by_region_slug(
        self, session: AsyncSession
    ) -> None:
        await add_schedule(session, make_schedule(Region.LVIV))
        await add_schedule(session, make_schedule(Region.KYIV))
        current = await get_current_snapshots(session, None, MOMENT)

        found = await find_schedules(session, ScheduleFilters(), current, MOMENT)

        assert [item.region for item in found] == [Region.KYIV, Region.LVIV]

    async def test_a_region_without_the_window_days_is_reported(
        self, session: AsyncSession
    ) -> None:
        await add_schedule(session, make_schedule(Region.KYIV))
        current = await get_current_snapshots(session, None, MOMENT)
        filters = ScheduleFilters(region=[Region.KYIV, Region.LVIV])

        with pytest.raises(RegionDaysNotFoundError, match="lvivska-oblast"):
            await find_schedules(session, filters, current, MOMENT)

    async def test_no_schedules_at_all_means_no_days(
        self, session: AsyncSession
    ) -> None:
        with pytest.raises(NoDaysError, match="today or tomorrow"):
            await find_schedules(session, ScheduleFilters(), {}, MOMENT)

    async def test_an_unknown_queue_is_reported_with_its_region(
        self, session: AsyncSession
    ) -> None:
        await add_schedule(session, make_schedule(queues={"1.1": day_slots()}))
        current = await get_current_snapshots(session, None, MOMENT)
        filters = ScheduleFilters(region=[Region.KYIV], queue=["9.9"])

        with pytest.raises(QueueNotFoundError, match=r"kyiv/9\.9"):
            await find_schedules(session, filters, current, MOMENT)


class TestGetRegions:
    async def test_lists_every_region_with_the_covered_ones_first(
        self, session: AsyncSession
    ) -> None:
        await add_schedule(session, make_schedule(Region.LVIV))

        regions = await get_regions(session, MOMENT)

        assert len(regions) == len(Region)
        assert regions[0].region is Region.LVIV
        assert regions[0].status is Freshness.FRESH
        assert regions[0].sources == ["dtek"]

    async def test_a_region_without_schedule_is_no_data(
        self, session: AsyncSession
    ) -> None:
        regions = await get_regions(session, MOMENT)

        assert {info.status for info in regions} == {Freshness.NO_DATA}

    async def test_a_stale_region_keeps_its_schedule_but_is_marked_stale(
        self, session: AsyncSession
    ) -> None:
        await add_schedule(
            session, make_schedule(), checked_at=MOMENT - stale_after() * 2
        )

        (kyiv,) = await get_regions(session, MOMENT, RegionFilters(has_schedule=True))

        assert kyiv.status is Freshness.STALE
        assert kyiv.has_schedule

    async def test_a_region_without_schedule_shows_the_last_check_of_any_source(
        self, session: AsyncSession
    ) -> None:
        await report_check(session, "dtek", Region.LVIV, MOMENT)

        regions = await get_regions(session, MOMENT)

        (lviv,) = (info for info in regions if info.region is Region.LVIV)
        assert not lviv.has_schedule
        assert lviv.checked_at is not None


class TestRegionSchedule:
    async def test_returns_the_best_provider_only(self, session: AsyncSession) -> None:
        await add_schedule(session, make_schedule(), source="dtek")
        await add_schedule(session, make_schedule(), source="yasno")

        found = await get_region_schedule(session, Region.KYIV, MOMENT)

        assert found.source == "dtek"
        assert found.alternatives == []

    async def test_an_unknown_region_is_not_found(self, session: AsyncSession) -> None:
        await add_schedule(session, make_schedule(Region.KYIV))

        with pytest.raises(RegionNotFoundError, match="lvivska-oblast"):
            await get_region_schedule(session, Region.LVIV, MOMENT)

    async def test_an_unknown_queue_is_not_found(self, session: AsyncSession) -> None:
        await add_schedule(session, make_schedule(queues={"1.1": day_slots()}))

        with pytest.raises(QueueNotFoundError, match=r"kyiv/3\.1"):
            await get_region_schedule(session, Region.KYIV, MOMENT, "3.1")


class TestListRegionQueues:
    async def test_sorts_queues_numerically(self, session: AsyncSession) -> None:
        queues = {name: day_slots() for name in ("10.1", "2.1", "1.2", "1.1")}
        await add_schedule(session, make_schedule(queues=queues))

        found = await list_region_queues(session, Region.KYIV, MOMENT)

        assert found.queues == ["1.1", "1.2", "2.1", "10.1"]
        assert found.source == "dtek"

    async def test_uses_the_day_of_the_given_moment(
        self, session: AsyncSession
    ) -> None:
        days = {
            DAY: {"1.1": day_slots()},
            TOMORROW: {"1.1": day_slots(), "1.2": day_slots()},
        }
        await add_schedule(session, make_schedule(days=days))
        next_day = datetime.combine(TOMORROW, time(0, 10), tzinfo=TIMEZONE)

        found = await list_region_queues(session, Region.KYIV, next_day)

        assert found.queues == ["1.1", "1.2"]

    async def test_a_schedule_ending_before_the_moment_is_not_found(
        self, session: AsyncSession
    ) -> None:
        await add_schedule(session, make_schedule())
        next_day = datetime.combine(TOMORROW, time(0, 10), tzinfo=TIMEZONE)

        with pytest.raises(RegionNotFoundError):
            await list_region_queues(session, Region.KYIV, next_day)

    async def test_a_region_without_a_schedule_is_not_found(
        self, session: AsyncSession
    ) -> None:
        with pytest.raises(RegionNotFoundError):
            await list_region_queues(session, Region.KYIV, MOMENT)


class TestQueueOutlook:
    async def test_an_all_off_queue_is_off_with_no_change_ahead(
        self, session: AsyncSession
    ) -> None:
        days = {
            DAY: {"1.1": OFF * SLOTS_PER_DAY},
            TOMORROW: {"1.1": OFF * SLOTS_PER_DAY},
        }
        await add_schedule(session, make_schedule(days=days))

        outlook = await get_queue_outlook(session, Region.KYIV, "1.1", MOMENT)

        assert outlook.power is Power.OFF
        assert outlook.changes_at is None
        assert outlook.source == "dtek"

    async def test_an_all_on_queue_is_on_with_no_outage_ahead(
        self, session: AsyncSession
    ) -> None:
        days = {
            DAY: {"1.1": ON * SLOTS_PER_DAY},
            TOMORROW: {"1.1": ON * SLOTS_PER_DAY},
        }
        await add_schedule(session, make_schedule(days=days))

        outlook = await get_queue_outlook(session, Region.KYIV, "1.1", MOMENT)

        assert outlook.power is Power.ON
        assert outlook.next_outage_start is None

    async def test_an_unpublished_tomorrow_does_not_count_as_a_change(
        self, session: AsyncSession
    ) -> None:
        await add_schedule(session, make_schedule(queues={"1.1": ON * SLOTS_PER_DAY}))

        outlook = await get_queue_outlook(session, Region.KYIV, "1.1", MOMENT)

        assert outlook.changes_at is None

    async def test_an_unknown_queue_is_not_found(self, session: AsyncSession) -> None:
        await add_schedule(session, make_schedule(queues={"1.1": day_slots()}))

        with pytest.raises(QueueNotFoundError):
            await get_queue_outlook(session, Region.KYIV, "4.4", MOMENT)

    async def test_after_midnight_the_next_day_becomes_today(
        self, session: AsyncSession
    ) -> None:
        days = {
            DAY: {"1.1": ON * SLOTS_PER_DAY},
            TOMORROW: {"1.1": day_slots((0, 1))},
        }
        await add_schedule(session, make_schedule(days=days))
        after_midnight = datetime.combine(TOMORROW, time(0, 10), tzinfo=TIMEZONE)

        outlook = await get_queue_outlook(session, Region.KYIV, "1.1", after_midnight)

        assert outlook.power is Power.OFF
        assert outlook.changes_at == datetime.combine(
            TOMORROW, time(1, 0), tzinfo=TIMEZONE
        )

    async def test_a_schedule_ending_yesterday_is_not_served_after_midnight(
        self, session: AsyncSession
    ) -> None:
        await add_schedule(session, make_schedule(queues={"1.1": day_slots()}))
        after_midnight = datetime.combine(TOMORROW, time(0, 10), tzinfo=TIMEZONE)

        with pytest.raises(RegionNotFoundError):
            await get_queue_outlook(session, Region.KYIV, "1.1", after_midnight)
