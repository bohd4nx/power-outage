from datetime import datetime

import pytest

from app.regions import Region
from app.schedules import QUEUES
from app.scrapers import ParseError
from app.scrapers.rivneoblenergo import RivneService
from app.scrapers.rivneoblenergo.constants import PENDING, URL
from app.scrapers.rivneoblenergo.methods import build_schedule
from app.utils.dates import TIMEZONE
from tests.support.constants import NOW, TODAY, TOMORROW
from tests.support.fixtures import load_fixture
from tests.support.http import FakeHttp


def page() -> str:
    return load_fixture("rivneoblenergo_page.html")


def published(hours: str = "10:00-12:00") -> str:
    return page().replace(PENDING, hours)


class TestBuildSchedule:
    def test_day_still_awaited_is_no_schedule(self) -> None:
        assert build_schedule(page(), Region.RIVNE, NOW) is None

    def test_published_day_gives_every_sub_queue(self) -> None:
        schedule = build_schedule(published(), Region.RIVNE, NOW)

        assert schedule is not None
        assert schedule.region is Region.RIVNE
        assert list(schedule.days) == [TODAY]
        assert list(schedule.days[TODAY]) == list(QUEUES)
        assert schedule.days[TODAY]["1.1"] == "1" * 20 + "2" * 4 + "1" * 24

    def test_schedule_is_stamped_with_the_read_time(self) -> None:
        schedule = build_schedule(published(), Region.RIVNE, NOW)

        assert schedule is not None
        assert schedule.updated_at == NOW

    def test_several_intervals_in_a_cell_all_count(self) -> None:
        schedule = build_schedule(
            published("00:00-02:00, 08:30-10:00"), Region.RIVNE, NOW
        )

        assert schedule is not None
        assert schedule.days[TODAY]["6.2"] == "2" * 4 + "1" * 13 + "2" * 3 + "1" * 28

    def test_interval_up_to_midnight_fills_the_last_slot(self) -> None:
        schedule = build_schedule(published("23:30-24:00"), Region.RIVNE, NOW)

        assert schedule is not None
        assert schedule.days[TODAY]["1.1"] == "1" * 47 + "2"

    def test_past_day_is_not_read(self) -> None:
        later = datetime(2026, 11, 17, 3, 0, tzinfo=TIMEZONE)

        assert build_schedule(published(), Region.RIVNE, later) is None

    def test_past_day_is_dropped_but_following_one_is_kept(self) -> None:
        html = page()
        row = html[
            html.rindex("<tr", 0, html.index("16.11.2026")) : html.index(
                "</tr>", html.index("16.11.2026")
            )
            + 5
        ]
        two_days = html.replace(row, row + row.replace("16.11.2026", "17.11.2026"))
        later = datetime(2026, 11, 17, 3, 0, tzinfo=TIMEZONE)

        schedule = build_schedule(
            two_days.replace(PENDING, "10:00-12:00"), Region.RIVNE, later
        )

        assert schedule is not None
        assert list(schedule.days) == [TOMORROW]

    def test_row_with_a_foreign_cell_count_is_a_parse_error(self) -> None:
        html = published().replace(
            "16.11.2026</span></strong></span></td>",
            "16.11.2026</span></strong></span></td><td>x</td>",
            1,
        )

        with pytest.raises(ParseError, match="cells"):
            build_schedule(html, Region.RIVNE, NOW)

    def test_queues_with_an_empty_cell_on_a_published_day_have_power(self) -> None:
        # Так оператор показував доби, до яких графік не дійшов до всіх черг.
        html = page().replace(PENDING, "08:00 - 11:00", 2).replace(PENDING, "")

        schedule = build_schedule(html, Region.RIVNE, NOW)

        assert schedule is not None
        assert schedule.days[TODAY]["1.1"] == "1" * 16 + "2" * 6 + "1" * 26
        assert schedule.days[TODAY]["2.1"] == "1" * 48

    def test_a_day_of_only_empty_cells_is_no_schedule(self) -> None:
        assert build_schedule(page().replace(PENDING, ""), Region.RIVNE, NOW) is None

    def test_some_cells_published_and_some_awaited_is_a_parse_error(self) -> None:
        html = page().replace(PENDING, "10:00-12:00", 1)

        with pytest.raises(ParseError, match="unexpected cell"):
            build_schedule(html, Region.RIVNE, NOW)

    def test_cell_that_is_not_a_list_of_intervals_is_a_parse_error(self) -> None:
        with pytest.raises(ParseError, match="unexpected cell"):
            build_schedule(published("Відключень немає"), Region.RIVNE, NOW)

    def test_impossible_date_is_a_parse_error(self) -> None:
        html = published().replace("16.11.2026", "31.11.2026")

        with pytest.raises(ParseError, match="unreadable date"):
            build_schedule(html, Region.RIVNE, NOW)

    def test_unaligned_interval_is_a_parse_error(self) -> None:
        with pytest.raises(ParseError):
            build_schedule(published("10:10-12:00"), Region.RIVNE, NOW)

    @pytest.mark.parametrize(
        ("html", "match"),
        [
            pytest.param("<html></html>", "table not found", id="no-table"),
            pytest.param(
                "<table><tr><td>Графік Підчерга</td></tr></table>",
                "header not found",
                id="no-header-row",
            ),
            pytest.param(
                "<table><tr><td>Підчерга</td></tr></table>",
                "lists no queues",
                id="header-without-queues",
            ),
        ],
    )
    def test_page_without_the_table_or_its_header_is_a_parse_error(
        self, html: str, match: str
    ) -> None:
        with pytest.raises(ParseError, match=match):
            build_schedule(html, Region.RIVNE, NOW)


class TestRivneService:
    async def test_reads_the_disconnections_page_into_a_schedule_only(self) -> None:
        http = FakeHttp(published())

        result = await RivneService(http, lambda: NOW).scrape(Region.RIVNE)

        assert http.urls == [URL]
        assert result.schedule is not None
        assert result.notice is None

    async def test_awaited_day_is_a_successful_check_with_no_schedule(self) -> None:
        result = await RivneService(FakeHttp(page()), lambda: NOW).scrape(Region.RIVNE)

        assert (result.schedule, result.notice) == (None, None)
