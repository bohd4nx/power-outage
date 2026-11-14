from datetime import UTC, datetime, timedelta

import pytest
from pydantic import TypeAdapter, ValidationError

from app.regions import Region
from app.schedules import SLOTS_PER_DAY, QueueFilters, RegionSchedule, ScheduleFilters
from app.schedules.constants import MAX_QUEUES
from app.schedules.schemas import DaySlots, QueueName, SourceName
from tests.support.constants import NOW, TODAY, TOMORROW
from tests.support.factories import ON, day_slots, make_schedule


class TestQueueName:
    @pytest.mark.parametrize("name", ["1", "9", "1.1", "6.2", "10", "12.2", "99.9"])
    def test_operator_queue_names_are_accepted(self, name: str) -> None:
        assert TypeAdapter(QueueName).validate_python(name) == name

    @pytest.mark.parametrize(
        "name",
        [
            pytest.param("0", id="zero"),
            pytest.param("01", id="leading-zero"),
            pytest.param("1.", id="dangling-dot"),
            pytest.param("1.10", id="two-digit-subqueue"),
            pytest.param("1.1.1", id="three-parts"),
            pytest.param(".1", id="no-queue"),
            pytest.param("100", id="three-digits"),
            pytest.param("-1", id="negative"),
            pytest.param("a", id="letters"),
            pytest.param(" 1.1", id="leading-space"),
            pytest.param("1.1\n", id="trailing-newline"),
            pytest.param("", id="empty"),
        ],
    )
    def test_anything_else_is_rejected(self, name: str) -> None:
        with pytest.raises(ValidationError):
            TypeAdapter(QueueName).validate_python(name)


class TestDaySlots:
    def test_forty_eight_known_or_unknown_slots_are_accepted(self) -> None:
        assert TypeAdapter(DaySlots).validate_python("012" * 16) == "012" * 16

    @pytest.mark.parametrize(
        "slots",
        [
            pytest.param(ON * 47, id="too-short"),
            pytest.param(ON * 49, id="too-long"),
            pytest.param("3" + ON * 47, id="unknown-symbol"),
            pytest.param("a" * SLOTS_PER_DAY, id="letters"),
            pytest.param("", id="empty"),
        ],
    )
    def test_anything_else_is_rejected(self, slots: str) -> None:
        with pytest.raises(ValidationError):
            TypeAdapter(DaySlots).validate_python(slots)


class TestRegionSchedule:
    def test_it_needs_at_least_one_day(self) -> None:
        with pytest.raises(ValidationError, match="days"):
            RegionSchedule(region=Region.KYIV, updated_at=NOW, days={})

    def test_a_queue_with_a_bad_name_is_rejected(self) -> None:
        with pytest.raises(ValidationError):
            make_schedule(queues={"1.10": day_slots()}, day=TODAY)

    def test_the_update_time_is_shown_in_kyiv_time(self) -> None:
        schedule = make_schedule(
            updated_at=datetime(2026, 11, 16, 1, 0, tzinfo=UTC), day=TODAY
        )

        assert schedule.updated_at.utcoffset() == timedelta(hours=2)


class TestFingerprint:
    def test_a_new_update_time_alone_is_not_a_change(self) -> None:
        first = make_schedule(day=TODAY, updated_at=NOW)
        second = make_schedule(day=TODAY, updated_at=NOW + timedelta(hours=1))

        assert first.fingerprint() == second.fingerprint()

    def test_other_slots_are_a_change(self) -> None:
        first = make_schedule(queues={"1.1": day_slots((2, 4))}, day=TODAY)
        second = make_schedule(queues={"1.1": day_slots((2, 5))}, day=TODAY)

        assert first.fingerprint() != second.fingerprint()

    def test_another_day_is_a_change(self) -> None:
        assert (
            make_schedule(day=TODAY).fingerprint()
            != make_schedule(day=TOMORROW).fingerprint()
        )

    def test_another_queue_name_is_a_change(self) -> None:
        first = make_schedule(queues={"1.1": day_slots()}, day=TODAY)
        second = make_schedule(queues={"1.2": day_slots()}, day=TODAY)

        assert first.fingerprint() != second.fingerprint()

    def test_the_order_of_days_and_queues_does_not_matter(self) -> None:
        first = make_schedule(
            days={
                TODAY: {"1.1": day_slots(), "1.2": day_slots((1, 2))},
                TOMORROW: {"1.1": day_slots()},
            }
        )
        second = make_schedule(
            days={
                TOMORROW: {"1.1": day_slots()},
                TODAY: {"1.2": day_slots((1, 2)), "1.1": day_slots()},
            }
        )

        assert first.fingerprint() == second.fingerprint()


class TestScheduleFilters:
    def test_a_queue_needs_a_region(self) -> None:
        with pytest.raises(ValidationError, match="requires `region`"):
            ScheduleFilters(queue=["1.1"])

    def test_a_queue_with_a_region_is_accepted(self) -> None:
        filters = ScheduleFilters(region=[Region.KYIV], queue=["1.1"])

        assert filters.queue == ["1.1"]

    def test_repeated_queues_are_counted_once(self) -> None:
        filters = ScheduleFilters(region=[Region.KYIV], queue=["2.1", "1.1", "2.1"])

        assert filters.queue == ["2.1", "1.1"]

    def test_a_bad_queue_name_is_rejected(self) -> None:
        with pytest.raises(ValidationError):
            ScheduleFilters(region=[Region.KYIV], queue=["x"])

    def test_only_today_and_tomorrow_can_be_asked(self) -> None:
        with pytest.raises(ValidationError, match="date"):
            ScheduleFilters.model_validate({"date": "yesterday"})

    def test_unknown_parameters_are_rejected(self) -> None:
        with pytest.raises(ValidationError, match="extra_forbidden"):
            ScheduleFilters.model_validate({"limit": 5})

    def test_more_queues_than_the_limit_are_rejected(self) -> None:
        queues = [f"{number}.1" for number in range(1, MAX_QUEUES + 2)]

        with pytest.raises(ValidationError, match="at most"):
            ScheduleFilters(region=[Region.KYIV], queue=queues)

    def test_repeated_regions_are_counted_once(self) -> None:
        filters = ScheduleFilters(region=[Region.LVIV, Region.KYIV, Region.LVIV])

        assert filters.region == [Region.LVIV, Region.KYIV]


class TestQueueFilters:
    def test_a_queue_is_required(self) -> None:
        with pytest.raises(ValidationError, match="queue"):
            QueueFilters.model_validate({"region": "kyiv"})

    def test_a_region_is_required(self) -> None:
        with pytest.raises(ValidationError, match="region"):
            QueueFilters.model_validate({"queue": "1.1"})

    def test_an_operator_queue_name_is_accepted(self) -> None:
        assert QueueFilters(region=Region.KYIV, queue="2.1").queue == "2.1"

    @pytest.mark.parametrize("queue", ["x", "1.10", "0", ""], ids=repr)
    def test_a_bad_queue_name_is_rejected(self, queue: str) -> None:
        with pytest.raises(ValidationError):
            QueueFilters(region=Region.KYIV, queue=queue)

    def test_a_list_of_queues_is_rejected(self) -> None:
        with pytest.raises(ValidationError):
            QueueFilters.model_validate({"region": "kyiv", "queue": ["1.1", "2.1"]})

    def test_unknown_parameters_are_rejected(self) -> None:
        with pytest.raises(ValidationError, match="extra_forbidden"):
            QueueFilters.model_validate(
                {"queue": "1.1", "region": "kyiv", "date": "today"}
            )


class TestSourceName:
    def test_any_text_is_a_source_name(self) -> None:
        assert TypeAdapter(SourceName).validate_python("some-oblenergo") == (
            "some-oblenergo"
        )
