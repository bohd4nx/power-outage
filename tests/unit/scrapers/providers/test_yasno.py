import json
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest

from app.notices import NoticeKind
from app.regions import Region
from app.schedules import SLOTS_PER_DAY
from app.scrapers import ParseError, parse_json
from app.scrapers.yasno import OPERATORS, YasnoService
from app.scrapers.yasno.constants import BASE_URL
from app.scrapers.yasno.methods import build_schedule, day_slots, extract_notice
from app.scrapers.yasno.schemas import GROUPS_ADAPTER, Day
from tests.support.constants import NOW, TODAY, TOMORROW
from tests.support.fixtures import load_fixture
from tests.support.http import FakeHttp

WHOLE_DAY_ON = [{"start": 0, "end": 1440, "type": "NotPlanned"}]
KYIV_URL = f"{BASE_URL}/25/dsos/902/planned-outages"
DNIPRO_URL = f"{BASE_URL}/3/dsos/301/planned-outages"


def day(
    slots: list[dict[str, Any]], status: str = "ScheduleApplies", on: str = "2026-11-16"
) -> dict[str, Any]:
    return {"slots": slots, "date": f"{on}T00:00:00+02:00", "status": status}


def waiting() -> dict[str, Any]:
    return day([], "WaitingForSchedule", "2026-11-17")


def emergency(on: str) -> dict[str, Any]:
    return day([], "EmergencyShutdowns", on)


def payload(today: dict[str, Any], tomorrow: dict[str, Any] | None = None) -> str:
    return json.dumps(
        {
            "1.1": {
                "today": today,
                "tomorrow": tomorrow or waiting(),
                "updatedOn": "2026-11-15T19:00:01+00:00",
            }
        }
    )


def groups_of(text: str) -> dict[str, Any]:
    return parse_json(GROUPS_ADAPTER, text, "Yasno")


class TestBuildSchedule:
    def test_real_kyiv_payload_becomes_todays_schedule(self) -> None:
        schedule = build_schedule(
            groups_of(load_fixture("yasno_kyiv.json")), Region.KYIV
        )

        assert schedule is not None
        assert schedule.region is Region.KYIV
        assert list(schedule.days) == [TODAY]
        assert list(schedule.days[TODAY]) == ["1.1", "2.1", "3.1", "10.1"]
        assert {len(slots) for slots in schedule.days[TODAY].values()} == {
            SLOTS_PER_DAY
        }

    def test_group_slots_follow_the_definite_stretches(self) -> None:
        schedule = build_schedule(
            groups_of(load_fixture("yasno_kyiv.json")), Region.KYIV
        )

        assert schedule is not None
        assert (
            schedule.days[TODAY]["1.1"]
            == "1" * 16 + "2" * 10 + "1" * 4 + "2" * 10 + "1" * 8
        )

    def test_update_time_is_the_latest_group_update(self) -> None:
        schedule = build_schedule(
            groups_of(load_fixture("yasno_kyiv.json")), Region.KYIV
        )

        assert schedule is not None
        assert schedule.updated_at == datetime(2026, 11, 15, 19, 0, 1, tzinfo=UTC)

    def test_dnipro_payload_reads_the_same_way(self) -> None:
        schedule = build_schedule(
            groups_of(load_fixture("yasno_dnipro_dnem.json")), Region.DNIPROPETROVSK
        )

        assert schedule is not None
        assert list(schedule.days[TODAY]) == ["1.1", "1.2", "2.1"]

    def test_day_waiting_for_its_schedule_is_left_out(self) -> None:
        schedule = build_schedule(groups_of(payload(day(WHOLE_DAY_ON))), Region.KYIV)

        assert schedule is not None
        assert list(schedule.days) == [TODAY]

    def test_published_tomorrow_is_read_too(self) -> None:
        tomorrow = day(
            [
                {"start": 0, "end": 60, "type": "Definite"},
                {"start": 60, "end": 1440, "type": "NotPlanned"},
            ],
            on="2026-11-17",
        )

        schedule = build_schedule(
            groups_of(payload(day(WHOLE_DAY_ON), tomorrow)), Region.KYIV
        )

        assert schedule is not None
        assert list(schedule.days) == [TODAY, TOMORROW]
        assert schedule.days[TOMORROW]["1.1"] == "22" + "1" * 46

    def test_nothing_published_at_all_is_no_schedule(self) -> None:
        text = payload(day([], "WaitingForSchedule"))

        assert build_schedule(groups_of(text), Region.KYIV) is None

    def test_applying_day_without_slots_is_left_out(self) -> None:
        assert build_schedule(groups_of(payload(day([]))), Region.KYIV) is None

    def test_day_with_an_unknown_status_is_skipped(self) -> None:
        odd = day([{"start": 0, "end": 1440, "type": "Definite"}], "SomethingNew")

        assert build_schedule(groups_of(payload(odd)), Region.KYIV) is None

    def test_emergency_day_gives_no_slots(self) -> None:
        text = payload(emergency("2026-11-16"))

        assert build_schedule(groups_of(text), Region.KYIV) is None

    def test_date_is_taken_from_the_kyiv_midnight_offset(self) -> None:
        shifted = {**day(WHOLE_DAY_ON), "date": "2026-11-15T22:00:00+00:00"}

        schedule = build_schedule(groups_of(payload(shifted)), Region.KYIV)

        assert schedule is not None
        assert list(schedule.days) == [TODAY]

    @pytest.mark.parametrize("kind", ["Possible", "Unknown"])
    def test_a_possible_or_unknown_stretch_is_unknown_power(self, kind: str) -> None:
        stretches = [
            {"start": 0, "end": 600, "type": "NotPlanned"},
            {"start": 600, "end": 720, "type": kind},
            {"start": 720, "end": 1440, "type": "NotPlanned"},
        ]

        schedule = build_schedule(groups_of(payload(day(stretches))), Region.KYIV)

        assert schedule is not None
        assert schedule.days[TODAY]["1.1"] == "1" * 20 + "0" * 4 + "1" * 24

    def test_a_slot_type_the_client_does_not_know_is_a_parse_error(self) -> None:
        text = payload(day([{"start": 0, "end": 1440, "type": "Mystery"}]))

        with pytest.raises(ParseError, match="Yasno"):
            groups_of(text)

    @pytest.mark.parametrize(
        "text",
        [
            pytest.param("not json", id="not-json"),
            pytest.param("[]", id="array"),
            pytest.param('{"1.1": {}}', id="group-without-days"),
            pytest.param('{"1.1": {"today": 1, "tomorrow": 2}}', id="days-not-objects"),
        ],
    )
    def test_unexpected_payload_is_a_parse_error(self, text: str) -> None:
        with pytest.raises(ParseError, match="Yasno"):
            groups_of(text)

    @pytest.mark.parametrize("value", ["tomorrow", 20261116, None])
    def test_a_day_date_that_is_not_a_date_is_a_parse_error(self, value: Any) -> None:
        text = payload(day(WHOLE_DAY_ON)).replace(
            '"2026-11-16T00:00:00+02:00"', json.dumps(value)
        )

        with pytest.raises(ParseError, match="Yasno"):
            groups_of(text)

    def test_queue_name_outside_the_format_is_a_parse_error(self) -> None:
        text = payload(day(WHOLE_DAY_ON)).replace('"1.1"', '"group one"')

        with pytest.raises(ParseError, match="invalid schedule"):
            build_schedule(groups_of(text), Region.KYIV)


class TestDaySlots:
    @pytest.mark.parametrize(
        ("start", "end"),
        [
            pytest.param(10, 60, id="start-off-the-half-hour"),
            pytest.param(0, 1450, id="end-off-the-half-hour"),
            pytest.param(60, 30, id="backwards"),
            pytest.param(-30, 30, id="before-midnight"),
            pytest.param(0, 1470, id="past-the-day"),
        ],
    )
    def test_stretch_off_the_half_hour_or_out_of_the_day_is_a_parse_error(
        self, start: int, end: int
    ) -> None:
        stretch = Day.model_validate(
            day([{"start": start, "end": end, "type": "Definite"}])
        )

        with pytest.raises(ParseError):
            day_slots(stretch)

    def test_last_half_hour_of_the_day_is_off(self) -> None:
        stretch = Day.model_validate(
            day(
                [
                    {"start": 0, "end": 1410, "type": "NotPlanned"},
                    {"start": 1410, "end": 1440, "type": "Definite"},
                ]
            )
        )

        assert day_slots(stretch) == "1" * 47 + "2"


class TestExtractNotice:
    def test_emergency_day_is_an_emergency_announcement(self) -> None:
        notice = extract_notice(
            groups_of(payload(emergency("2026-11-16"))), Region.KYIV, TODAY
        )

        assert notice is not None
        assert notice.region is Region.KYIV
        assert notice.kinds == [NoticeKind.EMERGENCY]
        assert notice.text == "Діють екстрені відключення 16.11.2026."
        assert notice.applies_on == TODAY

    def test_every_emergency_day_is_named_once_in_date_order(self) -> None:
        text = payload(emergency("2026-11-16"), emergency("2026-11-17"))

        notice = extract_notice(groups_of(text), Region.KYIV, TODAY)

        assert notice is not None
        assert notice.text == "Діють екстрені відключення 16.11.2026 та 17.11.2026."

    def test_regular_schedule_has_no_announcement(self) -> None:
        groups = groups_of(load_fixture("yasno_kyiv.json"))

        assert extract_notice(groups, Region.KYIV, TODAY) is None


class TestYasnoService:
    async def test_kyiv_reads_its_own_endpoint_into_a_schedule_only(self) -> None:
        http = FakeHttp(load_fixture("yasno_kyiv.json"))

        result = await YasnoService(http, "yasno", lambda: NOW).scrape(Region.KYIV)

        assert http.urls == [KYIV_URL]
        assert result.schedule is not None
        assert result.notice is None

    async def test_dnipro_reads_its_own_endpoint(self) -> None:
        http = FakeHttp(load_fixture("yasno_dnipro_dnem.json"))

        result = await YasnoService(http, "yasno-dnem", lambda: NOW).scrape(
            Region.DNIPROPETROVSK
        )

        assert http.urls == [DNIPRO_URL]
        assert result.schedule is not None
        assert result.schedule.region is Region.DNIPROPETROVSK

    async def test_cek_is_its_own_source_with_its_own_endpoint(self) -> None:
        http = FakeHttp(load_fixture("yasno_dnipro_dnem.json"))
        service = YasnoService(http, "yasno-cek", lambda: NOW)

        result = await service.scrape(Region.DNIPROPETROVSK)

        assert service.source == "yasno-cek"
        assert http.urls == [DNIPRO_URL.replace("/dsos/301/", "/dsos/303/")]
        assert result.schedule is not None

    def test_every_operator_is_a_distinct_source_for_its_own_regions(self) -> None:
        services = [YasnoService(FakeHttp(), source) for source in OPERATORS]

        assert [service.source for service in services] == [
            "yasno",
            "yasno-dnem",
            "yasno-cek",
        ]
        assert [service.regions for service in services] == [
            (Region.KYIV,),
            (Region.DNIPROPETROVSK,),
            (Region.DNIPROPETROVSK,),
        ]

    async def test_emergency_tomorrow_gives_today_schedule_and_a_notice(self) -> None:
        text = payload(day(WHOLE_DAY_ON), emergency("2026-11-17"))

        result = await YasnoService(FakeHttp(text), "yasno", lambda: NOW).scrape(
            Region.KYIV
        )

        assert result.schedule is not None
        assert list(result.schedule.days) == [TODAY]
        assert result.notice is not None
        assert result.notice.text == "Діють екстрені відключення 17.11.2026."

    async def test_emergency_days_without_any_schedule_withdraw_it(self) -> None:
        text = payload(emergency("2026-11-16"))

        result = await YasnoService(FakeHttp(text), "yasno", lambda: NOW).scrape(
            Region.KYIV
        )

        assert result.schedule is None
        assert result.withdrawn is True

    async def test_a_published_day_beside_an_emergency_one_is_not_a_withdrawal(
        self,
    ) -> None:
        text = payload(day(WHOLE_DAY_ON), emergency("2026-11-17"))

        result = await YasnoService(FakeHttp(text), "yasno", lambda: NOW).scrape(
            Region.KYIV
        )

        assert result.withdrawn is False

    async def test_a_day_waiting_for_its_schedule_is_not_a_withdrawal(self) -> None:
        text = payload(day([], "WaitingForSchedule"))

        result = await YasnoService(FakeHttp(text), "yasno", lambda: NOW).scrape(
            Region.KYIV
        )

        assert result.withdrawn is False

    async def test_nothing_published_is_a_successful_empty_check(self) -> None:
        text = payload(day([], "WaitingForSchedule"))

        result = await YasnoService(FakeHttp(text), "yasno", lambda: NOW).scrape(
            Region.KYIV
        )

        assert (result.schedule, result.notice) == (None, None)

    async def test_unaligned_stretch_fails_the_scrape(self) -> None:
        text = payload(day([{"start": 10, "end": 60, "type": "Definite"}]))

        with pytest.raises(ParseError):
            await YasnoService(FakeHttp(text), "yasno", lambda: NOW).scrape(Region.KYIV)

    async def test_malformed_json_fails_the_scrape(self) -> None:
        with pytest.raises(ParseError, match="Yasno"):
            await YasnoService(FakeHttp("{}["), "yasno", lambda: NOW).scrape(
                Region.KYIV
            )


class TestNoticeDay:
    @pytest.mark.parametrize(
        "clock", [NOW, NOW + timedelta(days=1)], ids=["now", "a-day-later"]
    )
    async def test_the_day_of_the_notice_is_the_one_yasno_names_whatever_the_clock(
        self, clock: datetime
    ) -> None:
        text = payload(day(WHOLE_DAY_ON), emergency("2026-11-17"))

        result = await YasnoService(FakeHttp(text), "yasno", lambda: clock).scrape(
            Region.KYIV
        )

        assert result.notice is not None
        assert result.notice.applies_on == date(2026, 11, 17)
