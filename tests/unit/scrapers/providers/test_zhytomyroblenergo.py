from datetime import date, datetime, timedelta

import pytest

from app.notices import NoticeKind
from app.regions import Region
from app.schedules import QUEUES, SLOTS_PER_DAY
from app.scrapers import ParseError
from app.scrapers.zhytomyroblenergo import ZhytomyrService
from app.scrapers.zhytomyroblenergo.constants import URL
from app.scrapers.zhytomyroblenergo.methods import (
    build_schedule,
    extract_days,
    extract_notice,
    extract_updated_at,
)
from tests.support.constants import NOW, TODAY, TOMORROW
from tests.support.fixtures import load_fixture
from tests.support.http import FakeHttp

UPDATED = "Дата оновлення інформації - 19:00 16.11.2026"


def page() -> str:
    return load_fixture("zhytomyr_schedule.html")


def with_second_day() -> str:
    html = page()
    start = html.index(">", html.index("<table x:str")) + 1
    end = html.index("</table>", start)
    return html[:end] + html[start:end].replace("16.11.2026", "17.11.2026") + html[end:]


class TestExtractDays:
    def test_real_page_has_twelve_queues_of_48_slots(self) -> None:
        days = extract_days(page())

        assert list(days) == [TODAY]
        assert list(days[TODAY]) == list(QUEUES)
        assert {len(slots) for slots in days[TODAY].values()} == {SLOTS_PER_DAY}

    def test_white_is_power_on_and_red_is_power_off(self) -> None:
        slots = extract_days(page())[TODAY]

        assert slots["1.1"] == "111111222222111111111111111111112222221111111111"
        assert slots["2.1"] == "222222111111222221111112222211111111111111111111"
        assert set("".join(slots.values())) == {"1", "2"}

    def test_second_date_header_starts_a_second_day(self) -> None:
        days = extract_days(with_second_day())

        assert list(days) == [TODAY, TOMORROW]
        assert days[TODAY] == days[TOMORROW]

    def test_unknown_colour_is_a_parse_error(self) -> None:
        with pytest.raises(ParseError, match="unknown slot colour '#00ff00'"):
            extract_days(page().replace("#ff3333", "#00ff00", 1))

    def test_cell_without_background_is_a_parse_error(self) -> None:
        with pytest.raises(ParseError, match="unknown slot colour ''"):
            extract_days(page().replace("background: #ff3333", "color: red", 1))

    def test_queue_rows_before_any_date_are_a_parse_error(self) -> None:
        html = page()
        grid = html.index("<table x:str")
        header = html[html.index("<tr>", grid) : html.index("</tr>", grid) + 5]

        with pytest.raises(ParseError, match="before any date"):
            extract_days(html.replace(header, "", 1))

    def test_date_header_with_a_day_out_of_the_month_is_a_parse_error(self) -> None:
        with pytest.raises(ParseError, match="unreadable date"):
            extract_days(page().replace("16.11.2026", "31.11.2026"))

    def test_page_without_a_grid_has_no_days(self) -> None:
        assert extract_days("<html><body>Нічого</body></html>") == {}

    def test_a_row_holding_other_tables_is_skipped(self) -> None:
        wrapped = f"<table><tr><td>{page()}</td></tr></table>"

        assert extract_days(wrapped) == extract_days(page())

    def test_a_row_with_a_queue_label_but_without_slot_cells_is_not_a_queue(
        self,
    ) -> None:
        html = "<table><tr><td>1.1</td><td>x</td></tr></table>"

        assert extract_days(html) == {}


class TestExtractUpdatedAt:
    def test_update_time_is_read_in_kyiv_time(self) -> None:
        assert extract_updated_at(page()).isoformat() == "2026-11-16T19:00:00+02:00"

    def test_page_without_the_update_time_is_a_parse_error(self) -> None:
        with pytest.raises(ParseError, match="update time not found"):
            extract_updated_at(page().replace("Дата оновлення інформації", "Інше"))

    def test_impossible_update_date_is_a_parse_error(self) -> None:
        html = page().replace(UPDATED, "Дата оновлення інформації - 02:30 31.11.2026")

        with pytest.raises(ParseError, match="unreadable date"):
            extract_updated_at(html)


class TestBuildSchedule:
    def test_schedule_carries_region_update_time_and_days(self) -> None:
        schedule = build_schedule(page(), Region.ZHYTOMYR)

        assert schedule.region is Region.ZHYTOMYR
        assert schedule.updated_at.isoformat() == "2026-11-16T19:00:00+02:00"
        assert list(schedule.days) == [TODAY]

    def test_page_without_a_grid_is_a_parse_error(self) -> None:
        html = f"<html><body>{UPDATED}</body></html>"

        with pytest.raises(ParseError, match="no schedule grid"):
            build_schedule(html, Region.ZHYTOMYR)

    def test_grid_without_the_update_time_is_a_parse_error(self) -> None:
        html = page().replace("Дата оновлення інформації", "Інше")

        with pytest.raises(ParseError, match="update time"):
            build_schedule(html, Region.ZHYTOMYR)


class TestExtractNotice:
    def test_banner_is_a_scheduled_announcement_with_network_limits(
        self,
    ) -> None:
        notice = extract_notice(page(), Region.ZHYTOMYR, TODAY)

        assert notice is not None
        assert notice.region is Region.ZHYTOMYR
        assert notice.kinds == [NoticeKind.NETWORK_LIMITS, NoticeKind.SCHEDULED]
        assert notice.applies_on == date(2026, 11, 16)
        assert notice.text.startswith("УВАГА! ВАЖЛИВА ІНФОРМАЦІЯ! На 16.11.2026р.")
        assert "з 22:00 до 24:00 - 2,0 черги" in notice.text
        assert notice.text.endswith("2,0 черги")
        assert "Пошук" not in notice.text

    def test_page_without_the_banner_has_no_announcement(self) -> None:
        html = page()
        html = html[: html.index("<h3")] + html[html.index("</h3>") + 5 :]

        assert extract_notice(html, Region.ZHYTOMYR, TODAY) is None

    def test_a_heading_without_the_marker_is_not_an_announcement(self) -> None:
        assert extract_notice("<h3>Новини</h3>", Region.ZHYTOMYR, TODAY) is None


class TestZhytomyrService:
    async def test_reads_the_search_page_into_schedule_and_notice(self) -> None:
        http = FakeHttp(page())

        result = await ZhytomyrService(http, lambda: NOW).scrape(Region.ZHYTOMYR)

        assert http.urls == [URL]
        assert result.schedule is not None
        assert list(result.schedule.days) == [TODAY]
        assert result.notice is not None
        assert result.notice.kinds == [
            NoticeKind.NETWORK_LIMITS,
            NoticeKind.SCHEDULED,
        ]

    async def test_page_without_the_marker_is_rejected_before_parsing(self) -> None:
        http = FakeHttp("<html>Just a moment...</html>")

        with pytest.raises(AssertionError, match="Дата оновлення"):
            await ZhytomyrService(http, lambda: NOW).scrape(Region.ZHYTOMYR)

    async def test_changed_grid_fails_the_scrape(self) -> None:
        http = FakeHttp(page().replace("#ff3333", "#00ff00", 1))

        with pytest.raises(ParseError, match="unknown slot colour"):
            await ZhytomyrService(http, lambda: NOW).scrape(Region.ZHYTOMYR)


class TestNoticeDay:
    @pytest.mark.parametrize(
        ("clock", "expected"),
        [
            pytest.param(NOW, TODAY, id="now"),
            pytest.param(NOW + timedelta(days=1), TOMORROW, id="a-day-later"),
        ],
    )
    async def test_a_relative_day_in_the_banner_is_counted_from_the_clock(
        self, clock: datetime, expected: date
    ) -> None:
        http = FakeHttp(page().replace("На 16.11.2026р.", "На сьогодні"))

        result = await ZhytomyrService(http, lambda: clock).scrape(Region.ZHYTOMYR)

        assert result.notice is not None
        assert result.notice.applies_on == expected
