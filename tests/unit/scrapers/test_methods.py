import pytest
from pydantic import BaseModel, TypeAdapter

from app.notices import NoticeKind
from app.regions import Region
from app.schedules import SLOTS_PER_DAY, PowerState
from app.scrapers import (
    ParseError,
    has_intervals,
    intervals_to_slots,
    make_schedule,
    notice_from,
    outages_to_slots,
    parse_datetime,
    parse_json,
    queue_slots,
    ranges_to_slots,
    stamp_from_time,
)
from app.utils.dates import TIMEZONE
from tests.support.constants import NOW, TODAY
from tests.support.factories import OFF, ON


class Payload(BaseModel):
    value: int


PAYLOAD = TypeAdapter(Payload)


class TestParseJson:
    def test_returns_the_document_as_the_adapter_type(self) -> None:
        assert parse_json(PAYLOAD, '{"value": 3}', "payload") == Payload(value=3)

    @pytest.mark.parametrize(
        "text",
        ['{"value": "x"}', "[]", "<html>", ""],
        ids=["wrong type", "wrong shape", "html", "empty"],
    )
    def test_another_shape_is_a_parse_error_naming_the_document(
        self, text: str
    ) -> None:
        with pytest.raises(ParseError, match="unexpected payload format"):
            parse_json(PAYLOAD, text, "payload")


class TestMakeSchedule:
    def test_builds_the_schedule_of_the_region(self) -> None:
        schedule = make_schedule(Region.KYIV, NOW, {TODAY: {"1.1": ON * SLOTS_PER_DAY}})

        assert schedule.region is Region.KYIV
        assert schedule.days == {TODAY: {"1.1": ON * SLOTS_PER_DAY}}

    @pytest.mark.parametrize("queue", ["", "x", "1.10", "0.1"], ids=repr)
    def test_a_queue_name_outside_the_format_is_a_parse_error(self, queue: str) -> None:
        with pytest.raises(ParseError, match="invalid schedule"):
            make_schedule(Region.KYIV, NOW, {TODAY: {queue: ON * SLOTS_PER_DAY}})

    def test_slots_of_the_wrong_length_are_a_parse_error(self) -> None:
        with pytest.raises(ParseError, match="invalid schedule"):
            make_schedule(Region.KYIV, NOW, {TODAY: {"1.1": ON * 47}})


class TestRangesToSlots:
    def test_marks_each_range_with_its_state(self) -> None:
        slots = ranges_to_slots([(0, 60, PowerState.OFF), (60, 90, PowerState.ON)])

        assert slots == OFF * 2 + ON * 46

    @pytest.mark.parametrize(
        "ranges",
        [
            [(30, 15, PowerState.OFF)],
            [(0, 1450, PowerState.OFF)],
            [(-30, 30, PowerState.OFF)],
            [(10, 60, PowerState.OFF)],
            [(0, 45, PowerState.OFF)],
        ],
        ids=[
            "backwards",
            "past midnight",
            "negative",
            "unaligned start",
            "unaligned end",
        ],
    )
    def test_an_invalid_range_is_a_parse_error(
        self, ranges: list[tuple[int, int, PowerState]]
    ) -> None:
        with pytest.raises(ParseError, match="invalid range"):
            ranges_to_slots(ranges)


class TestIntervalsToSlots:
    def test_switches_off_the_listed_intervals(self) -> None:
        assert intervals_to_slots("02:30 - 04:30, 23:30 - 24:00") == (
            ON * 5 + OFF * 4 + ON * (SLOTS_PER_DAY - 10) + OFF
        )

    def test_the_end_of_the_day_is_24_00(self) -> None:
        assert intervals_to_slots("00:00-24:00") == OFF * SLOTS_PER_DAY

    def test_an_end_at_00_00_means_the_end_of_the_day(self) -> None:
        assert intervals_to_slots("23:30-00:00") == ON * (SLOTS_PER_DAY - 1) + OFF

    def test_an_end_at_23_59_means_the_end_of_the_day(self) -> None:
        assert intervals_to_slots("22:00 - 23:59") == ON * (SLOTS_PER_DAY - 4) + OFF * 4

    def test_a_whole_interval_inside_zero_stays_a_parse_error(self) -> None:
        with pytest.raises(ParseError):
            intervals_to_slots("00:00-00:00")

    def test_text_without_intervals_keeps_the_power_on(self) -> None:
        assert intervals_to_slots("світло є") == ON * SLOTS_PER_DAY

    @pytest.mark.parametrize(
        "text", ["10:15-12:00", "10:00-12:20"], ids=["start", "end"]
    )
    def test_an_unaligned_boundary_is_a_parse_error(self, text: str) -> None:
        with pytest.raises(ParseError, match="invalid range"):
            intervals_to_slots(text)

    def test_an_interval_ending_before_it_starts_is_a_parse_error(self) -> None:
        with pytest.raises(ParseError):
            intervals_to_slots("10:00-09:00")


class TestQueueSlots:
    @pytest.mark.parametrize(
        "text",
        [
            "Підчерга 1.1 – 10:00-14:00; 20:00-24:00.",
            "1.1 10:00-14:00; 20:00-24:00",
            "1.1 10 :00 - 14:00 , 20 :00 - 24:00",
            "1.1 — 10:00 — 14:00, 20:00 – 24:00",
        ],
        ids=["dash and dot", "plain", "spaces", "long dashes"],
    )
    def test_reads_a_run_however_the_site_writes_it(self, text: str) -> None:
        assert queue_slots(text) == {"1.1": ON * 20 + OFF * 8 + ON * 12 + OFF * 8}

    def test_finds_every_queue_of_a_list(self) -> None:
        queues = queue_slots(
            "1.1 01:00-02:00; 22:00-24:00 1.2 03:00-04:00 6.2 00:00-24:00"
        )

        assert list(queues) == ["1.1", "1.2", "6.2"]
        assert queues["6.2"] == OFF * SLOTS_PER_DAY

    def test_reads_only_the_run_after_a_queue_so_footer_times_do_not_leak(self) -> None:
        queues = queue_slots(
            "1.1 10:00-12:00. Графік роботи: 08:00-17:00, дзвінки 09:00-18:00"
        )

        assert queues["1.1"] == ON * 20 + OFF * 4 + ON * (SLOTS_PER_DAY - 24)

    @pytest.mark.parametrize(
        "text",
        ["Оновлено 15.11.2026 10:00-12:00", "o 12.1.2026 08:00-09:00", "Графік", ""],
        ids=["date", "short date", "no queue", "empty"],
    )
    def test_a_date_is_not_taken_for_a_queue(self, text: str) -> None:
        assert queue_slots(text) == {}

    def test_a_queue_named_twice_keeps_its_first_run(self) -> None:
        queues = queue_slots("1.1 00:00-01:00 ... 1.1 05:00-06:00")

        assert queues == {"1.1": OFF * 2 + ON * 46}

    def test_a_nonsense_interval_in_a_run_is_a_parse_error(self) -> None:
        with pytest.raises(ParseError):
            queue_slots("1.1 10:00-09:00")


class TestHasIntervals:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [("10:00 - 12:00", True), ("з 10:00", False), ("", False)],
        ids=["interval", "single time", "empty"],
    )
    def test_detects_an_interval(self, text: str, expected: bool) -> None:
        assert has_intervals(text) is expected


class TestParseDatetime:
    def test_reads_a_kyiv_moment(self) -> None:
        moment = parse_datetime("16.11.2026 03:00", "%d.%m.%Y %H:%M")

        assert moment == NOW
        assert moment.tzinfo == TIMEZONE

    @pytest.mark.parametrize(
        "text",
        ["", "yesterday", "31.02.2026 10:00", "16.11.2026"],
        ids=["empty", "word", "no such day", "no time"],
    )
    def test_an_unreadable_text_is_a_parse_error(self, text: str) -> None:
        with pytest.raises(ParseError, match="unreadable date and time"):
            parse_datetime(text, "%d.%m.%Y %H:%M")


class TestOutagesToSlots:
    def test_pairs_become_off_slots(self) -> None:
        assert outages_to_slots([("00:00", "01:00"), ("23:00", "24:00")]) == (
            OFF * 2 + ON * 44 + OFF * 2
        )

    def test_no_pairs_keep_the_power_on(self) -> None:
        assert outages_to_slots([]) == ON * SLOTS_PER_DAY

    @pytest.mark.parametrize("pair", [("1000", "12:00"), ("", ""), ("10:00", "soon")])
    def test_a_pair_not_in_the_time_format_is_a_parse_error(
        self, pair: tuple[str, str]
    ) -> None:
        with pytest.raises(ParseError, match="unreadable outage intervals"):
            outages_to_slots([pair])


class TestStampFromTime:
    def test_is_the_latest_such_time_not_after_the_current_moment(self) -> None:
        assert stamp_from_time(3, 0, NOW).hour == 3

    @pytest.mark.parametrize(("hour", "minute"), [(25, 0), (10, 60)])
    def test_a_time_off_the_clock_is_a_parse_error(
        self, hour: int, minute: int
    ) -> None:
        with pytest.raises(ParseError, match="unreadable time"):
            stamp_from_time(hour, minute, NOW)


class TestNoticeFrom:
    HTML = '<div class="a"> Діють   стабілізаційні відключення. </div><p class="b"></p>'

    def test_builds_the_notice_from_the_first_matching_element(self) -> None:
        notice = notice_from(self.HTML, Region.KYIV, ".a", TODAY)

        assert notice is not None
        assert notice.region is Region.KYIV
        assert notice.text == "Діють стабілізаційні відключення."
        assert NoticeKind.SCHEDULED in notice.kinds

    @pytest.mark.parametrize(
        "selector", [".missing", ".b"], ids=["no element", "empty element"]
    )
    def test_none_when_there_is_no_text(self, selector: str) -> None:
        assert notice_from(self.HTML, Region.KYIV, selector, TODAY) is None
