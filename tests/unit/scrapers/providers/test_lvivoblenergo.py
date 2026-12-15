from datetime import date, datetime

import pytest

from app.notices import NoticeKind
from app.regions import Region
from app.schedules import QUEUES, SLOTS_PER_DAY
from app.scrapers import JSON_HEADERS, ParseError
from app.scrapers.lvivoblenergo import LvivService
from app.scrapers.lvivoblenergo.constants import (
    NEWS_URL,
    TODAY_URL,
    TOMORROW_URL,
)
from app.scrapers.lvivoblenergo.methods import (
    build_schedule,
    extract_notice,
    parse_item,
)
from app.utils.dates import TIMEZONE
from tests.support.constants import NOW
from tests.support.fixtures import load_fixture
from tests.support.http import FakeHttp

DAY = date(2026, 10, 17)


def today() -> str:
    return load_fixture("lvivoblenergo_today.json")


def empty() -> str:
    return load_fixture("lvivoblenergo_empty.json")


def news() -> str:
    return load_fixture("lvivoblenergo_news.json")


class TestParseItem:
    def test_real_item_has_twelve_queues_of_48_slots(self) -> None:
        parsed = parse_item(today())

        assert parsed is not None
        day, stamp, queues = parsed
        assert day == DAY
        assert stamp == datetime(2026, 10, 17, 18, 56, tzinfo=TIMEZONE)
        assert list(queues) == list(QUEUES)
        assert {len(slots) for slots in queues.values()} == {SLOTS_PER_DAY}

    def test_outage_hours_become_off_slots(self) -> None:
        queues = parse_item(today())[2]  # type: ignore[index]

        assert queues["1.1"] == "1" * 40 + "2" * 4 + "1" * 4
        assert queues["6.2"] == "1" * SLOTS_PER_DAY

    def test_several_intervals_of_one_queue_are_all_read(self) -> None:
        html = today().replace(
            "Електроенергії немає з 20:00 до 22:00.",
            "Електроенергії немає з 02:00 до 04:00, з 22:00 до 00:00.",
        )

        slots = parse_item(html)[2]["1.1"]  # type: ignore[index]

        assert slots == "1" * 4 + "2" * 4 + "1" * 36 + "2" * 4

    def test_empty_item_means_nothing_is_published(self) -> None:
        assert parse_item(empty()) is None

    def test_unreadable_queue_line_is_a_parse_error(self) -> None:
        html = today().replace("Електроенергії немає з 20:00 до 22:00.", "Уточнюється.")

        with pytest.raises(ParseError, match="queue 1\\.1"):
            parse_item(html)

    def test_text_without_queue_lines_is_a_parse_error(self) -> None:
        html = today().replace("Група ", "Queue ")

        with pytest.raises(ParseError, match="no queue lines"):
            parse_item(html)

    def test_text_without_a_day_is_a_parse_error(self) -> None:
        html = today().replace("Графік погодинних відключень на", "Графік на")

        with pytest.raises(ParseError, match="day or update time"):
            parse_item(html)

    def test_not_json_is_a_parse_error(self) -> None:
        with pytest.raises(ParseError):
            parse_item("[]")


class TestBuildSchedule:
    def test_nothing_published_gives_no_schedule(self) -> None:
        assert build_schedule([empty(), empty()], Region.LVIV) is None

    def test_both_days_are_served_and_the_newest_update_stamps_them(self) -> None:
        tomorrow = (
            today()
            .replace("на 17.10.2026", "на 18.10.2026")
            .replace("18:56 17.10.2026", "19:30 17.10.2026")
        )

        schedule = build_schedule([today(), tomorrow], Region.LVIV)

        assert schedule is not None
        assert list(schedule.days) == [DAY, date(2026, 10, 18)]
        assert schedule.updated_at == datetime(2026, 10, 17, 19, 30, tzinfo=TIMEZONE)

    def test_a_day_named_twice_takes_the_newer_update(self) -> None:
        newer = (
            today()
            .replace("18:56 17", "19:30 17")
            .replace("з 20:00 до 22:00", "з 08:00 до 10:00")
        )

        schedule = build_schedule([today(), newer], Region.LVIV)

        assert schedule is not None
        assert schedule.days[DAY]["1.1"].startswith("1" * 16 + "2" * 4)

    def test_an_older_update_of_a_day_is_ignored(self) -> None:
        older = (
            today()
            .replace("18:56 17", "17:00 17")
            .replace("з 20:00 до 22:00", "з 08:00 до 10:00")
        )

        schedule = build_schedule([today(), older], Region.LVIV)

        assert schedule is not None
        assert schedule.days[DAY]["1.1"].startswith("1" * 40 + "2" * 4)


class TestExtractNotice:
    def test_a_fresh_news_title_about_the_schedule_is_the_notice(self) -> None:
        notice = extract_notice(news(), Region.LVIV, date(2026, 10, 2))

        assert notice is not None
        assert notice.kinds == [NoticeKind.SCHEDULED]
        assert notice.text.startswith("Оновлені графіки погодинних вимкнень")

    def test_a_news_item_older_than_two_days_is_not_an_announcement(self) -> None:
        assert extract_notice(news(), Region.LVIV, date(2026, 10, 4)) is None

    def test_an_app_advert_that_lists_outage_kinds_is_not_an_announcement(
        self,
    ) -> None:
        assert extract_notice(news(), Region.LVIV, date(2026, 11, 22)) is None

    def test_not_a_list_is_a_parse_error(self) -> None:
        with pytest.raises(ParseError):
            extract_notice("{}", Region.LVIV, date(2026, 11, 22))


class TestService:
    async def test_polls_today_and_tomorrow_only(self) -> None:
        http = FakeHttp({TODAY_URL: today(), TOMORROW_URL: empty(), NEWS_URL: "[]"})

        result = await LvivService(http, lambda: NOW).scrape(Region.LVIV)

        assert result.schedule is not None
        assert result.notice is None
        assert sorted(http.urls) == sorted([TODAY_URL, TOMORROW_URL, NEWS_URL])
        assert http.headers == {
            TODAY_URL: JSON_HEADERS,
            TOMORROW_URL: JSON_HEADERS,
            NEWS_URL: JSON_HEADERS,
        }

    async def test_empty_items_are_a_successful_check_without_a_schedule(self) -> None:
        http = FakeHttp({TODAY_URL: empty(), TOMORROW_URL: empty(), NEWS_URL: "[]"})

        result = await LvivService(http, lambda: NOW).scrape(Region.LVIV)

        assert result.schedule is None
