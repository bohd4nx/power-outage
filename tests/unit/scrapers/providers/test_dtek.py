import json
import re
from datetime import date, datetime, timedelta

import pytest

from app.notices import NoticeKind
from app.regions import Region
from app.schedules import QUEUES
from app.scrapers import ParseError
from app.scrapers.dtek import DtekService, build_schedule
from app.scrapers.dtek.constants import URLS
from app.scrapers.dtek.enums import HourState
from app.scrapers.dtek.methods import extract_fact, hours_to_slots
from tests.support.constants import NOW, TODAY, TOMORROW
from tests.support.fixtures import load_fixture
from tests.support.http import FakeHttp

DAY_KEY = "1794780000"
NOTICE_HTML = '<div class="m-attention__text">{}</div>'


@pytest.fixture
def page() -> str:
    return load_fixture("dtek_oem.html")


@pytest.fixture
def empty_page() -> str:
    return load_fixture("dtek_dem_empty.html")


def with_hours(**states: HourState) -> dict[int, HourState]:
    hours = dict.fromkeys(range(1, 25), HourState.YES)
    hours.update({int(hour): state for hour, state in states.items()})
    return hours


class TestExtractFact:
    def test_blocked_page_is_a_parse_error(self) -> None:
        with pytest.raises(ParseError, match="not found"):
            extract_fact("<html><script>/* Incapsula */</script></html>")

    def test_an_unknown_hour_state_is_a_parse_error(self, page: str) -> None:
        with pytest.raises(ParseError, match="unexpected schedule format"):
            extract_fact(page.replace('"yes"', '"blackout"', 1))

    def test_a_queue_that_does_not_cover_24_hours_is_a_parse_error(
        self, page: str
    ) -> None:
        with pytest.raises(ParseError, match=r"hours 1\.\.24"):
            extract_fact(page.replace('"24":"no"', '"25":"no"', 1))

    def test_an_unreadable_update_time_is_a_parse_error(self, page: str) -> None:
        with pytest.raises(ParseError, match="unexpected schedule format"):
            extract_fact(page.replace('"update":"16.11.2026', '"update":"yesterday', 1))

    def test_a_missing_update_time_is_a_parse_error(self, page: str) -> None:
        broken = re.sub(r'"update":"[^"]*"', '"update":null', page, count=1)

        with pytest.raises(ParseError, match="unexpected schedule format"):
            extract_fact(broken)

    def test_truncated_json_is_a_parse_error(self) -> None:
        with pytest.raises(ParseError, match="unexpected schedule format"):
            extract_fact('DisconSchedule.fact = {"data": ')

    def test_an_empty_list_of_days_means_the_site_publishes_nothing(
        self, empty_page: str
    ) -> None:
        assert extract_fact(empty_page).data == {}


class TestHoursToSlots:
    def test_an_hour_is_two_half_hour_slots(self) -> None:
        hours = with_hours(**{"3": HourState.FIRST, "4": HourState.SECOND})

        assert hours_to_slots(hours)[4:8] == "2112"

    def test_a_possible_outage_in_one_half_hour_is_unknown_only_there(self) -> None:
        hours = with_hours(**{"3": HourState.MAYBE_FIRST, "4": HourState.MAYBE_SECOND})

        assert hours_to_slots(hours)[4:8] == "0110"

    def test_a_possible_outage_for_the_whole_hour_is_unknown(self) -> None:
        assert hours_to_slots(with_hours(**{"1": HourState.MAYBE}))[:4] == "0011"

    def test_the_last_hour_ends_at_midnight(self) -> None:
        assert hours_to_slots(with_hours(**{"24": HourState.NO}))[-2:] == "22"


class TestBuildSchedule:
    def test_the_real_page_gives_the_day_with_twelve_sub_queues(
        self, page: str
    ) -> None:
        schedule = build_schedule(extract_fact(page), Region.ODESA)

        assert schedule.region is Region.ODESA
        assert schedule.updated_at.isoformat() == "2026-11-16T00:55:00+02:00"
        assert list(schedule.days) == [TODAY]
        assert sorted(schedule.days[TODAY]) == list(QUEUES)

    def test_queue_1_1_matches_the_site(self, page: str) -> None:
        # Вимкнено 09:30-13:30 і 20:00-24:00, як показує сторінка оператора.
        schedule = build_schedule(extract_fact(page), Region.ODESA)

        assert schedule.days[TODAY]["1.1"] == "1" * 19 + "2" * 8 + "1" * 13 + "2" * 8

    def test_a_page_with_today_and_tomorrow_yields_both_days(self, page: str) -> None:
        fact = extract_fact(page)
        fact.data[int(DAY_KEY) + 86400] = fact.data[int(DAY_KEY)]

        schedule = build_schedule(fact, Region.ODESA)

        assert list(schedule.days) == [TODAY, TOMORROW]
        assert schedule.days[TOMORROW] == schedule.days[TODAY]

    def test_a_day_key_beyond_the_calendar_is_a_parse_error(self, page: str) -> None:
        fact = extract_fact(page)
        fact.data[10**15] = fact.data[int(DAY_KEY)]

        with pytest.raises(ParseError, match="unreadable day"):
            build_schedule(fact, Region.ODESA)

    def test_a_midnight_key_is_a_kyiv_date_across_the_dst_change(self) -> None:
        # Київська опівніч 2027-03-28 (ніч переходу на літній час) — це 22:00 UTC
        # попереднього дня; доба все одно має бути 28 березня.
        text = json.dumps(
            {
                "data": {
                    "1806184800": {
                        "GPV1.1": dict.fromkeys(map(str, range(1, 25)), "yes")
                    }
                },
                "update": "27.03.2027 20:00",
            }
        )

        schedule = build_schedule(
            extract_fact(f"DisconSchedule.fact = {text}"), Region.KYIV
        )

        assert list(schedule.days) == [date(2027, 3, 28)]


class TestService:
    @pytest.mark.parametrize("region", list(URLS), ids=lambda region: region.value)
    async def test_every_region_is_fetched_from_its_own_site(
        self, page: str, region: Region
    ) -> None:
        http = FakeHttp(page)

        await DtekService(http, lambda: NOW).scrape(region)

        assert http.urls == [URLS[region]]

    async def test_the_schedule_is_built_for_the_asked_region(self, page: str) -> None:
        result = await DtekService(FakeHttp(page), lambda: NOW).scrape(Region.ODESA)

        assert result.schedule is not None
        assert result.schedule.region is Region.ODESA
        assert result.notice is None

    async def test_nothing_published_is_no_schedule(self, empty_page: str) -> None:
        result = await DtekService(FakeHttp(empty_page), lambda: NOW).scrape(
            Region.KYIV
        )

        assert (result.schedule, result.notice) == (None, None)

    async def test_the_popup_is_returned_with_the_schedule(self, page: str) -> None:
        html = page.replace(
            "</body>", NOTICE_HTML.format("Діють екстрені відключення.") + "</body>"
        )

        result = await DtekService(FakeHttp(html), lambda: NOW).scrape(Region.ODESA)

        assert result.schedule is not None
        assert result.notice is not None
        assert result.notice.kinds == [NoticeKind.EMERGENCY]

    async def test_the_popup_is_returned_even_without_a_schedule(
        self, empty_page: str
    ) -> None:
        html = empty_page.replace(
            "</body>",
            NOTICE_HTML.format("Діють стабілізаційні відключення.") + "</body>",
        )

        result = await DtekService(FakeHttp(html), lambda: NOW).scrape(Region.KYIV)

        assert result.schedule is None
        assert result.notice is not None
        assert result.notice.kinds == [NoticeKind.SCHEDULED]

    async def test_the_dnipro_popup_is_emergency_and_scheduled(self, page: str) -> None:
        popup = load_fixture("dtek_notice_dnipro.html")

        result = await DtekService(FakeHttp(page + popup), lambda: NOW).scrape(
            Region.DNIPROPETROVSK
        )

        assert result.withdrawn is False
        assert result.notice is not None
        assert result.notice.kinds == [NoticeKind.EMERGENCY, NoticeKind.SCHEDULED]
        assert result.notice.text.startswith(
            "За розпорядженням НЕК Укренерго в м. Дніпро"
        )

    async def test_a_popup_saying_schedules_do_not_apply_drops_the_leftover_grid(
        self, page: str
    ) -> None:
        popup = load_fixture("dtek_notice_dnipro_emergency.html")

        result = await DtekService(FakeHttp(page + popup), lambda: NOW).scrape(
            Region.DNIPROPETROVSK
        )

        assert result.schedule is None
        assert result.withdrawn is True
        assert result.notice is not None
        assert result.notice.kinds == [NoticeKind.EMERGENCY]

    @pytest.mark.parametrize(
        "wording",
        [
            "Введені екстрені відключення. Графіки відключень не застосовуються.",
            "Введені екстрені відключення. Графіки відключень скасовано.",
            "Введені екстрені відключення. Графіки відключень призупинено.",
        ],
        ids=["not-applied", "cancelled", "suspended"],
    )
    async def test_other_wordings_of_no_schedule_drop_the_leftover_grid(
        self, page: str, wording: str
    ) -> None:
        html = page.replace("</body>", NOTICE_HTML.format(wording) + "</body>")

        result = await DtekService(FakeHttp(html), lambda: NOW).scrape(Region.ODESA)

        assert result.schedule is None
        assert result.withdrawn is True

    async def test_emergency_outages_in_part_of_the_region_keep_the_grid(
        self, page: str
    ) -> None:
        wording = (
            "У частині області графіки не діють, там введені екстрені відключення. "
            "В решті області діють графіки стабілізаційних відключень."
        )
        html = page.replace("</body>", NOTICE_HTML.format(wording) + "</body>")

        result = await DtekService(FakeHttp(html), lambda: NOW).scrape(Region.ODESA)

        assert result.schedule is not None
        assert result.withdrawn is False

    async def test_advice_to_avoid_emergency_outages_is_still_scheduled(
        self, page: str
    ) -> None:
        popup = load_fixture("dtek_notice_kyiv.html")

        result = await DtekService(FakeHttp(page + popup), lambda: NOW).scrape(
            Region.KYIV
        )

        assert result.notice is not None
        assert "екстрених відключень" in result.notice.text
        assert result.notice.kinds == [NoticeKind.SCHEDULED]

    async def test_an_empty_popup_is_no_announcement(self, page: str) -> None:
        html = page.replace("</body>", NOTICE_HTML.format(" <p> </p> ") + "</body>")

        result = await DtekService(FakeHttp(html), lambda: NOW).scrape(Region.ODESA)

        assert result.notice is None

    async def test_a_blocked_page_fails_the_scrape(self) -> None:
        http = FakeHttp("<html>DisconSchedule.fact = Incapsula</html>")

        with pytest.raises(ParseError):
            await DtekService(http, lambda: NOW).scrape(Region.KYIV)


class TestNoticeDay:
    @pytest.mark.parametrize(
        ("clock", "expected"),
        [
            pytest.param(NOW, TOMORROW, id="now"),
            pytest.param(
                NOW + timedelta(days=1), TOMORROW + timedelta(days=1), id="a-day-later"
            ),
        ],
    )
    async def test_a_relative_day_in_the_popup_is_counted_from_the_clock(
        self, page: str, clock: datetime, expected: date
    ) -> None:
        html = page.replace(
            "</body>", NOTICE_HTML.format("Діють відключення завтра.") + "</body>"
        )

        result = await DtekService(FakeHttp(html), lambda: clock).scrape(Region.ODESA)

        assert result.notice is not None
        assert result.notice.applies_on == expected
