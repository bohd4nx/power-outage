from datetime import date, datetime, timedelta

import pytest

from app.core import settings
from app.regions import Freshness, Region
from app.schedules import (
    SLOTS_PER_DAY,
    CurrentSnapshot,
    NoDaysError,
    NoSchedulesYetError,
    Power,
    PowerState,
    QueueNotFoundError,
    RegionDaysNotFoundError,
    RegionNotFoundError,
    day_window,
    missing_queues,
    require_served,
    slots_from_ranges,
    slots_string,
    snapshot_status,
)
from app.schedules.constants import UNKNOWN_DAY
from app.schedules.enums import Day
from app.schedules.methods import (
    build_response,
    filter_queues,
    narrow_queues,
    queue_outlook,
    queue_sort_key,
    rank_snapshots,
    require_days,
    require_queues,
    select_days,
    serve_days,
)
from app.schedules.schemas import QueueOutlook, RegionSchedule
from app.sources import SOURCE_PRIORITY
from app.sources.constants import STALE_AFTER_CYCLES
from app.utils.dates import TIMEZONE
from tests.support.constants import NOW, TODAY, TOMORROW
from tests.support.factories import OFF, ON, UNKNOWN, day_slots, make_schedule

PRIMARY = SOURCE_PRIORITY[0]
SECONDARY = SOURCE_PRIORITY[1]
UNLISTED = "other"
CYCLE = 900
BOTH = {TODAY, TOMORROW}
YESTERDAY = TODAY - timedelta(days=1)


def at(hour: int, minute: int = 0, day: date = TODAY) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=TIMEZONE)


def snapshot(
    snapshot_id: int,
    source: str = PRIMARY,
    region: Region = Region.KYIV,
    checked_at: datetime | None = NOW,
) -> CurrentSnapshot:
    return CurrentSnapshot(
        snapshot_id=snapshot_id,
        source=source,
        region=region,
        content_hash=f"hash-{snapshot_id}",
        updated_at=NOW,
        checked_at=checked_at,
    )


@pytest.fixture(autouse=True)
def fifteen_minute_cycle(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "SCRAPE_INTERVAL_SECONDS", CYCLE)


class TestSlotsString:
    def test_each_state_is_one_symbol(self) -> None:
        assert (
            slots_string([PowerState.ON, PowerState.OFF, PowerState.UNKNOWN]) == "120"
        )

    def test_no_states_give_an_empty_string(self) -> None:
        assert slots_string([]) == ""


class TestSlotsFromRanges:
    def test_no_ranges_mean_power_all_day(self) -> None:
        assert slots_from_ranges([]) == ON * SLOTS_PER_DAY

    def test_a_range_is_marked_in_half_hour_slots(self) -> None:
        assert slots_from_ranges([(120, 240, PowerState.OFF)]) == day_slots((2, 4))

    def test_several_ranges_are_combined(self) -> None:
        ranges = [(480, 630, PowerState.OFF), (120, 240, PowerState.OFF)]

        assert slots_from_ranges(ranges) == day_slots((2, 4), (8, 10.5))

    def test_a_later_range_overrides_an_earlier_one(self) -> None:
        ranges = [(0, 240, PowerState.OFF), (60, 120, PowerState.UNKNOWN)]

        assert slots_from_ranges(ranges) == OFF * 2 + UNKNOWN * 2 + OFF * 4 + ON * (
            SLOTS_PER_DAY - 8
        )

    def test_a_range_may_cover_the_whole_day(self) -> None:
        assert slots_from_ranges([(0, 1440, PowerState.OFF)]) == OFF * SLOTS_PER_DAY

    def test_a_range_may_end_at_midnight(self) -> None:
        assert slots_from_ranges([(1380, 1440, PowerState.OFF)]) == day_slots((23, 24))

    @pytest.mark.parametrize(
        "bounds",
        [
            pytest.param((10, 60), id="unaligned-start"),
            pytest.param((60, 100), id="unaligned-end"),
            pytest.param((60, 60), id="empty"),
            pytest.param((120, 60), id="reversed"),
            pytest.param((-30, 60), id="before-midnight"),
            pytest.param((1410, 1470), id="past-the-day"),
            pytest.param((1440, 1470), id="starts-after-the-day"),
        ],
    )
    def test_an_invalid_range_is_rejected(self, bounds: tuple[int, int]) -> None:
        start, end = bounds

        with pytest.raises(ValueError, match=f"invalid range {start}-{end}"):
            slots_from_ranges([(start, end, PowerState.OFF)])


class TestQueueOutlook:
    def outlook(self, days: dict[date, str], moment: datetime) -> QueueOutlook:
        return queue_outlook(Region.KYIV, "1.1", PRIMARY, Freshness.FRESH, days, moment)

    def test_the_answer_names_what_it_was_computed_for(self) -> None:
        found = queue_outlook(
            Region.LVIV, "2.1", SECONDARY, Freshness.STALE, {TODAY: day_slots()}, at(5)
        )

        assert (found.region, found.queue, found.source, found.status, found.at) == (
            Region.LVIV,
            "2.1",
            SECONDARY,
            Freshness.STALE,
            at(5),
        )

    def test_power_is_on_before_an_outage(self) -> None:
        found = self.outlook({TODAY: day_slots((2, 4), (8, 10.5))}, at(1))

        assert (
            found.power,
            found.changes_at,
            found.next_outage_start,
            found.next_outage_end,
        ) == (Power.ON, at(2), at(2), at(4))

    def test_power_is_off_inside_an_outage(self) -> None:
        found = self.outlook({TODAY: day_slots((2, 4), (8, 10.5))}, at(3))

        assert (
            found.power,
            found.changes_at,
            found.next_outage_start,
            found.next_outage_end,
        ) == (Power.OFF, at(4), at(8), at(10, 30))

    def test_a_moment_inside_a_slot_belongs_to_that_slot(self) -> None:
        assert self.outlook({TODAY: day_slots((2, 4))}, at(3, 45)).power is Power.OFF

    def test_a_slot_boundary_belongs_to_the_slot_that_starts_there(self) -> None:
        found = self.outlook({TODAY: day_slots((2, 4))}, at(4))

        assert (found.power, found.changes_at, found.next_outage_start) == (
            Power.ON,
            None,
            None,
        )

    def test_the_first_slot_of_the_day_is_the_current_one_at_midnight(self) -> None:
        found = self.outlook({TODAY: day_slots((0, 1))}, at(0))

        assert (found.power, found.changes_at) == (Power.OFF, at(1))

    def test_an_outage_that_spans_midnight_ends_on_the_next_day(self) -> None:
        days = {TODAY: day_slots((23, 24)), TOMORROW: day_slots((0, 2))}

        found = self.outlook(days, at(22))

        assert (found.changes_at, found.next_outage_start, found.next_outage_end) == (
            at(23),
            at(23),
            at(2, day=TOMORROW),
        )

    def test_an_outage_that_lasts_to_the_end_of_the_data_ends_there(self) -> None:
        found = self.outlook({TODAY: day_slots((22, 24))}, at(20))

        assert (found.next_outage_start, found.next_outage_end) == (
            at(22),
            at(0, day=TOMORROW),
        )

    def test_an_unknown_slot_ends_the_outage(self) -> None:
        slots = ON * 4 + OFF * 4 + UNKNOWN * 4 + ON * (SLOTS_PER_DAY - 12)

        found = self.outlook({TODAY: slots}, at(0))

        assert (found.next_outage_start, found.next_outage_end) == (at(2), at(4))

    def test_an_unpublished_day_is_not_a_change(self) -> None:
        found = self.outlook({TODAY: day_slots(), TOMORROW: UNKNOWN_DAY}, at(23))

        assert (found.power, found.changes_at, found.next_outage_start) == (
            Power.ON,
            None,
            None,
        )

    def test_an_unknown_gap_between_equal_states_is_not_a_change(self) -> None:
        slots = ON * 4 + UNKNOWN * 4 + ON * (SLOTS_PER_DAY - 8)

        assert self.outlook({TODAY: slots}, at(0)).changes_at is None

    def test_an_unknown_current_slot_changes_at_the_first_known_one(self) -> None:
        slots = UNKNOWN * 2 + ON * 46

        found = self.outlook({TODAY: slots}, at(0))

        assert (found.power, found.changes_at) == (Power.UNKNOWN, at(1))

    def test_a_moment_after_all_published_data_is_unknown(self) -> None:
        found = self.outlook({TODAY: day_slots((2, 4))}, at(10, day=TOMORROW))

        assert (
            found.power,
            found.changes_at,
            found.next_outage_start,
            found.next_outage_end,
        ) == (Power.UNKNOWN, None, None, None)

    def test_without_any_day_everything_is_unknown(self) -> None:
        assert self.outlook({}, at(10)).power is Power.UNKNOWN

    def test_the_days_may_be_given_in_any_order(self) -> None:
        days = {TOMORROW: day_slots((0, 2)), TODAY: day_slots((23, 24))}

        found = self.outlook(days, at(22))

        assert found.next_outage_end == at(2, day=TOMORROW)

    def test_the_moment_is_converted_to_kyiv_time(self) -> None:
        moment = datetime.fromisoformat("2026-11-16T01:00:00+00:00")

        found = self.outlook({TODAY: day_slots((2, 4))}, moment)

        assert (found.power, found.at.utcoffset()) == (Power.OFF, timedelta(hours=2))

    def test_slots_follow_wall_clock_time_on_the_day_the_clocks_change(self) -> None:
        change = date(2026, 3, 29)

        found = self.outlook({change: day_slots((5, 6))}, at(4, day=change))

        assert (found.next_outage_start, found.next_outage_end) == (
            at(5, day=change),
            at(6, day=change),
        )


class TestQueueSortKey:
    def test_queues_are_ordered_numerically(self) -> None:
        names = ["10.1", "2.1", "1.2", "1.1", "1", "10", "6.2"]

        assert sorted(names, key=queue_sort_key) == [
            "1",
            "1.1",
            "1.2",
            "2.1",
            "6.2",
            "10",
            "10.1",
        ]


class TestDayWindow:
    def test_without_a_day_it_is_today_and_tomorrow(self) -> None:
        assert day_window(TODAY) == {TODAY, TOMORROW}

    @pytest.mark.parametrize(
        ("day", "expected"),
        [(Day.TODAY, TODAY), (Day.TOMORROW, TOMORROW)],
        ids=["today", "tomorrow"],
    )
    def test_a_named_day_is_alone(self, day: Day, expected: date) -> None:
        assert day_window(TODAY, day) == {expected}

    def test_tomorrow_rolls_over_the_month(self) -> None:
        assert day_window(date(2026, 11, 30), Day.TOMORROW) == {date(2026, 12, 1)}


class TestSnapshotStatus:
    def test_a_recent_check_is_fresh(self) -> None:
        checked = NOW - timedelta(minutes=10)

        assert snapshot_status(snapshot(1, checked_at=checked), NOW) is Freshness.FRESH

    def test_three_missed_cycles_are_still_fresh(self) -> None:
        checked = NOW - timedelta(seconds=CYCLE * STALE_AFTER_CYCLES)

        assert snapshot_status(snapshot(1, checked_at=checked), NOW) is Freshness.FRESH

    def test_more_than_three_missed_cycles_are_stale(self) -> None:
        checked = NOW - timedelta(seconds=CYCLE * (STALE_AFTER_CYCLES) + 1)

        assert snapshot_status(snapshot(1, checked_at=checked), NOW) is Freshness.STALE

    def test_a_never_checked_provider_is_stale(self) -> None:
        assert snapshot_status(snapshot(1, checked_at=None), NOW) is Freshness.STALE


class TestRankSnapshots:
    def ranked(self, *snapshots: CurrentSnapshot) -> list[int]:
        return [found.snapshot_id for found in rank_snapshots(snapshots, NOW)]

    def stale(self, snapshot_id: int, source: str = PRIMARY) -> CurrentSnapshot:
        limit = timedelta(seconds=CYCLE * STALE_AFTER_CYCLES)
        return snapshot(
            snapshot_id, source, checked_at=NOW - limit - timedelta(seconds=1)
        )

    def test_a_fresh_provider_goes_before_a_stale_one_of_a_better_source(self) -> None:
        assert self.ranked(self.stale(1, PRIMARY), snapshot(2, SECONDARY)) == [2, 1]

    def test_a_never_checked_provider_counts_as_stale(self) -> None:
        never = snapshot(1, PRIMARY, checked_at=None)

        assert self.ranked(never, snapshot(2, UNLISTED)) == [2, 1]

    def test_the_source_priority_orders_fresh_providers(self) -> None:
        assert self.ranked(snapshot(1, SECONDARY), snapshot(2, PRIMARY)) == [2, 1]

    def test_a_source_outside_the_priority_list_goes_last(self) -> None:
        assert self.ranked(snapshot(1, UNLISTED), snapshot(2, SECONDARY)) == [2, 1]

    def test_the_source_priority_orders_stale_providers_too(self) -> None:
        assert self.ranked(self.stale(1, SECONDARY), self.stale(2, PRIMARY)) == [2, 1]

    def test_the_newest_snapshot_breaks_a_tie(self) -> None:
        assert self.ranked(snapshot(1), snapshot(3), snapshot(2)) == [3, 2, 1]

    def test_a_check_exactly_at_the_limit_is_still_fresh(self) -> None:
        limit = timedelta(seconds=CYCLE * STALE_AFTER_CYCLES)
        edge = snapshot(1, UNLISTED, checked_at=NOW - limit)

        assert self.ranked(self.stale(2, PRIMARY), edge) == [1, 2]

    def test_the_input_is_not_changed(self) -> None:
        snapshots = [snapshot(1, UNLISTED), snapshot(2)]

        rank_snapshots(snapshots, NOW)

        assert [found.snapshot_id for found in snapshots] == [1, 2]


class TestFilterQueues:
    SCHEDULE = make_schedule(
        days={
            TODAY: {"1.1": day_slots((1, 2)), "1.2": day_slots(), "2.1": day_slots()},
            TOMORROW: {"1.1": day_slots(), "2.1": day_slots()},
        }
    )

    def test_only_the_asked_queues_stay(self) -> None:
        found = filter_queues(self.SCHEDULE, ["1.1", "2.1"])

        assert found is not None
        assert {day: set(queues) for day, queues in found.days.items()} == {
            TODAY: {"1.1", "2.1"},
            TOMORROW: {"1.1", "2.1"},
        }

    def test_a_day_without_the_asked_queue_is_dropped(self) -> None:
        found = filter_queues(self.SCHEDULE, ["1.2"])

        assert found is not None
        assert list(found.days) == [TODAY]

    def test_nothing_is_returned_when_no_asked_queue_exists(self) -> None:
        assert filter_queues(self.SCHEDULE, ["9.9"]) is None

    def test_an_unknown_queue_among_known_ones_is_ignored(self) -> None:
        found = filter_queues(self.SCHEDULE, ["1.2", "9.9"])

        assert found is not None
        assert found.days[TODAY].keys() == {"1.2"}

    def test_the_original_is_not_changed(self) -> None:
        filter_queues(self.SCHEDULE, ["1.1"])

        assert self.SCHEDULE.days[TODAY].keys() == {"1.1", "1.2", "2.1"}


class TestSelectDays:
    def test_the_wanted_days_stay(self) -> None:
        schedule = make_schedule(
            days={TODAY: {"1.1": day_slots()}, TOMORROW: {"1.1": day_slots((1, 2))}}
        )

        found = select_days(schedule, {TODAY}, BOTH)

        assert found is not None
        assert list(found.days) == [TODAY]

    def test_an_unpublished_day_is_all_unknown_for_the_queues_of_a_known_day(
        self,
    ) -> None:
        schedule = make_schedule(
            queues={"1.1": day_slots(), "1.2": day_slots()}, day=TODAY
        )

        found = select_days(schedule, BOTH, BOTH)

        assert found is not None
        assert found.days[TOMORROW] == {"1.1": UNKNOWN_DAY, "1.2": UNKNOWN_DAY}

    def test_past_days_are_dropped(self) -> None:
        schedule = make_schedule(
            days={YESTERDAY: {"1.1": day_slots()}, TODAY: {"1.1": day_slots()}}
        )

        found = select_days(schedule, BOTH, BOTH)

        assert found is not None
        assert list(found.days) == [TODAY, TOMORROW]

    def test_a_schedule_with_only_past_days_is_not_served(self) -> None:
        schedule = make_schedule(day=YESTERDAY)

        assert select_days(schedule, BOTH, BOTH) is None

    def test_a_day_outside_the_window_does_not_count_as_known(self) -> None:
        schedule = make_schedule(day=TOMORROW)

        assert select_days(schedule, {TODAY}, {TODAY}) is None

    def test_days_come_in_chronological_order(self) -> None:
        schedule = make_schedule(
            days={TOMORROW: {"1.1": day_slots()}, TODAY: {"1.1": day_slots()}}
        )

        found = select_days(schedule, BOTH, BOTH)

        assert found is not None
        assert list(found.days) == [TODAY, TOMORROW]

    def test_the_update_time_is_kept(self) -> None:
        schedule = make_schedule(day=TODAY, updated_at=NOW - timedelta(hours=1))

        found = select_days(schedule, {TODAY}, BOTH)

        assert found is not None
        assert found.updated_at == NOW - timedelta(hours=1)


class TestServeDays:
    def test_each_region_gets_its_providers_in_order(self) -> None:
        stored = {1: make_schedule(day=TODAY), 2: make_schedule(day=TODAY)}
        current = {Region.KYIV: [snapshot(1), snapshot(2, SECONDARY)]}

        served = serve_days(current, stored, BOTH, BOTH)

        assert [item.source for item, _ in served[Region.KYIV]] == [PRIMARY, SECONDARY]

    def test_a_provider_without_a_wanted_day_is_dropped(self) -> None:
        stored = {1: make_schedule(day=YESTERDAY), 2: make_schedule(day=TODAY)}
        current = {Region.KYIV: [snapshot(1), snapshot(2, SECONDARY)]}

        served = serve_days(current, stored, BOTH, BOTH)

        assert [item.source for item, _ in served[Region.KYIV]] == [SECONDARY]

    def test_a_region_without_any_provider_is_left_out(self) -> None:
        stored = {
            1: make_schedule(day=YESTERDAY),
            3: make_schedule(Region.LVIV, day=TODAY),
        }
        current = {
            Region.KYIV: [snapshot(1)],
            Region.LVIV: [snapshot(3, region=Region.LVIV)],
        }

        served = serve_days(current, stored, BOTH, BOTH)

        assert list(served) == [Region.LVIV]

    def test_regions_are_ordered_by_slug(self) -> None:
        stored = {
            1: make_schedule(Region.LVIV, day=TODAY),
            2: make_schedule(Region.KYIV, day=TODAY),
        }
        current = {
            Region.LVIV: [snapshot(1, region=Region.LVIV)],
            Region.KYIV: [snapshot(2)],
        }

        served = serve_days(current, stored, BOTH, BOTH)

        assert list(served) == [Region.KYIV, Region.LVIV]

    def test_the_wanted_days_are_filled_in(self) -> None:
        stored = {1: make_schedule(day=TODAY)}

        served = serve_days({Region.KYIV: [snapshot(1)]}, stored, BOTH, BOTH)

        assert list(served[Region.KYIV][0][1].days) == [TODAY, TOMORROW]


class TestNarrowQueues:
    def served(self) -> dict[Region, list[tuple[CurrentSnapshot, RegionSchedule]]]:
        return {
            Region.KYIV: [
                (snapshot(1), make_schedule(queues={"1.1": day_slots()}, day=TODAY)),
                (
                    snapshot(2, SECONDARY),
                    make_schedule(queues={"2.1": day_slots()}, day=TODAY),
                ),
            ],
            Region.LVIV: [
                (
                    snapshot(3, region=Region.LVIV),
                    make_schedule(Region.LVIV, queues={"2.1": day_slots()}, day=TODAY),
                )
            ],
        }

    def test_a_provider_without_the_queue_is_dropped(self) -> None:
        narrowed = narrow_queues(self.served(), ["1.1"])

        assert [item.source for item, _ in narrowed[Region.KYIV]] == [PRIMARY]

    def test_a_region_without_the_queue_is_dropped(self) -> None:
        assert list(narrow_queues(self.served(), ["1.1"])) == [Region.KYIV]

    def test_providers_keep_only_the_asked_queues(self) -> None:
        narrowed = narrow_queues(self.served(), ["2.1", "1.1"])

        assert [found.days[TODAY].keys() for _, found in narrowed[Region.KYIV]] == [
            {"1.1"},
            {"2.1"},
        ]

    def test_no_queue_matches_nothing(self) -> None:
        assert narrow_queues(self.served(), ["9.9"]) == {}


class TestMissingQueues:
    def test_a_pair_that_is_absent_is_reported_as_region_slash_queue(self) -> None:
        schedules = [make_schedule(Region.KYIV, queues={"1.1": day_slots()}, day=TODAY)]

        missing = missing_queues(schedules, [Region.KYIV, Region.LVIV], ["1.1", "9.9"])

        assert missing == [
            f"{Region.KYIV}/9.9",
            f"{Region.LVIV}/1.1",
            f"{Region.LVIV}/9.9",
        ]

    def test_nothing_is_missing_when_all_pairs_are_present(self) -> None:
        schedules = [make_schedule(Region.KYIV, queues={"1.1": day_slots()}, day=TODAY)]

        assert missing_queues(schedules, [Region.KYIV], ["1.1"]) == []

    def test_a_queue_present_on_any_day_counts(self) -> None:
        schedule = make_schedule(
            Region.KYIV,
            days={TODAY: {"1.1": day_slots()}, TOMORROW: {"1.2": day_slots()}},
        )

        assert missing_queues([schedule], [Region.KYIV], ["1.2"]) == []

    def test_the_queue_of_another_region_does_not_count(self) -> None:
        schedules = [make_schedule(Region.LVIV, queues={"1.1": day_slots()}, day=TODAY)]

        assert missing_queues(schedules, [Region.KYIV], ["1.1"]) == [
            f"{Region.KYIV}/1.1"
        ]

    def test_without_schedules_everything_is_missing(self) -> None:
        assert missing_queues([], [Region.KYIV], ["1.1"]) == [f"{Region.KYIV}/1.1"]


class TestRequireServed:
    def test_a_region_that_is_not_served_is_named(self) -> None:
        with pytest.raises(RegionNotFoundError, match=rf"region: {Region.LVIV}\."):
            require_served({Region.KYIV: [snapshot(1)]}, [Region.LVIV])

    def test_all_absent_regions_are_named(self) -> None:
        with pytest.raises(RegionNotFoundError, match=f"{Region.LVIV}, {Region.ODESA}"):
            require_served({}, [Region.LVIV, Region.ODESA])

    def test_nothing_served_at_all_is_reported(self) -> None:
        with pytest.raises(NoSchedulesYetError, match="No schedules available yet"):
            require_served({}, [])

    def test_served_regions_pass(self) -> None:
        require_served({Region.KYIV: [snapshot(1)]}, [Region.KYIV])

    def test_no_particular_region_passes_when_something_is_served(self) -> None:
        require_served({Region.KYIV: [snapshot(1)]}, [])


class TestRequireDays:
    def test_a_region_without_days_is_named(self) -> None:
        served = {Region.KYIV: [(snapshot(1), make_schedule(Region.KYIV))]}

        with pytest.raises(RegionDaysNotFoundError, match=str(Region.LVIV)):
            require_days(served, [Region.KYIV, Region.LVIV])

    def test_nothing_served_at_all_is_reported(self) -> None:
        with pytest.raises(NoDaysError):
            require_days({}, [])

    def test_served_regions_pass(self) -> None:
        served = {Region.KYIV: [(snapshot(1), make_schedule(Region.KYIV))]}

        require_days(served, [Region.KYIV])


class TestRequireQueues:
    def test_a_missing_queue_is_named_with_its_region(self) -> None:
        served = {Region.KYIV: [(snapshot(1), make_schedule(Region.KYIV))]}

        with pytest.raises(QueueNotFoundError, match=f"{Region.KYIV}/9.9"):
            require_queues(served, [Region.KYIV], ["1.1", "9.9"])

    def test_present_queues_pass(self) -> None:
        served = {Region.KYIV: [(snapshot(1), make_schedule(Region.KYIV))]}

        require_queues(served, [Region.KYIV], ["1.1"])


class TestBuildResponse:
    def test_the_first_provider_is_the_answer(self) -> None:
        schedule = make_schedule(day=TODAY)

        found = build_response(Region.KYIV, [(snapshot(1), schedule)], NOW)

        assert (found.region, found.source, found.days, found.updated_at) == (
            Region.KYIV,
            PRIMARY,
            schedule.days,
            schedule.updated_at,
        )
        assert found.alternatives == []

    def test_the_rest_are_alternatives_in_order(self) -> None:
        providers = [
            (snapshot(1), make_schedule(day=TODAY)),
            (
                snapshot(2, SECONDARY),
                make_schedule(queues={"2.1": day_slots()}, day=TODAY),
            ),
            (snapshot(3, UNLISTED), make_schedule(day=TODAY)),
        ]

        found = build_response(Region.KYIV, providers, NOW)

        assert [
            (item.source, set(item.days[TODAY])) for item in found.alternatives
        ] == [
            (SECONDARY, {"2.1"}),
            (UNLISTED, {"1.1"}),
        ]

    def test_each_provider_has_its_own_status(self) -> None:
        providers = [
            (
                snapshot(1, checked_at=NOW - timedelta(hours=3)),
                make_schedule(day=TODAY),
            ),
            (snapshot(2, SECONDARY), make_schedule(day=TODAY)),
        ]

        found = build_response(Region.KYIV, providers, NOW)

        assert (found.status, found.alternatives[0].status) == (
            Freshness.STALE,
            Freshness.FRESH,
        )
