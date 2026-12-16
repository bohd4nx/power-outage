import json
from datetime import UTC, datetime

import pytest

from app.regions import Region
from app.schedules import QUEUES
from app.scrapers import ParseError
from app.scrapers.kirovohradoblenergo import KirovohradService
from app.scrapers.kirovohradoblenergo.constants import (
    GRAPHS_URL,
    PAGE_URL,
    SLOT_TIMES,
)
from app.scrapers.kirovohradoblenergo.methods import (
    build_schedule,
    extract_token,
    times_to_slots,
)
from tests.support.constants import NOW, TODAY
from tests.support.fixtures import load_fixture
from tests.support.http import PostHttp


def all_on() -> dict[str, str]:
    return dict.fromkeys(SLOT_TIMES, "0")


@pytest.fixture
def graphs() -> str:
    return load_fixture("kirovohrad_graphs.json")


@pytest.fixture
def page() -> str:
    return load_fixture("kirovohrad_page.html")


class TestTimesToSlots:
    def test_zero_is_on_one_is_off_and_ten_is_a_possible_outage(self) -> None:
        times = all_on() | {"01:00": "1", "01:30": "10"}

        assert times_to_slots(times)[2:4] == "20"

    def test_a_missing_half_hour_is_a_parse_error(self) -> None:
        with pytest.raises(ParseError, match="unexpected slot data"):
            times_to_slots({"00:00": "0"})

    def test_an_unknown_value_is_a_parse_error(self) -> None:
        with pytest.raises(ParseError, match="unexpected slot data"):
            times_to_slots(all_on() | {"05:00": "7"})


class TestBuildSchedule:
    def test_the_real_graphs_are_filed_under_today_with_twelve_queues(
        self, graphs: str
    ) -> None:
        schedule = build_schedule(graphs, Region.KIROVOHRAD, NOW)

        assert schedule is not None
        assert schedule.region is Region.KIROVOHRAD
        assert list(schedule.days) == [TODAY]
        assert list(schedule.days[TODAY]) == list(QUEUES)

    def test_the_schedule_is_stamped_with_the_read_time(self, graphs: str) -> None:
        schedule = build_schedule(graphs, Region.KIROVOHRAD, NOW)

        assert schedule is not None
        assert schedule.updated_at == NOW

    def test_just_after_kyiv_midnight_the_schedule_is_already_todays(
        self, graphs: str
    ) -> None:
        # 22:30 UTC — це вже 00:30 наступної доби в Києві.
        moment = datetime(2026, 11, 15, 22, 30, tzinfo=UTC)

        schedule = build_schedule(graphs, Region.KIROVOHRAD, moment)

        assert schedule is not None
        assert list(schedule.days) == [TODAY]

    def test_the_real_boundaries_read_as_unknown_around_an_outage(
        self, graphs: str
    ) -> None:
        times = json.loads(graphs)["data"]["1.1"]["times"]
        assert (times["11:30"], times["12:00"], times["14:00"]) == ("10", "1", "10")

        slots = times_to_slots(times)

        assert (slots[23], slots[24:28], slots[28]) == ("0", "2222", "0")

    @pytest.mark.parametrize(
        "text",
        ['{"success": false, "data": {}}', '{"success": true, "data": {}}'],
        ids=["failed", "empty"],
    )
    def test_no_graphs_published_is_no_schedule(self, text: str) -> None:
        assert build_schedule(text, Region.KIROVOHRAD, NOW) is None

    @pytest.mark.parametrize(
        "text", ["not json", "[]", '{"success": true}'], ids=["text", "list", "no-data"]
    )
    def test_an_unexpected_response_is_a_parse_error(self, text: str) -> None:
        with pytest.raises(ParseError, match="unexpected graphs format"):
            build_schedule(text, Region.KIROVOHRAD, NOW)

    def test_a_queue_name_outside_the_format_is_a_parse_error(self) -> None:
        text = json.dumps({"success": True, "data": {"queue-x": {"times": all_on()}}})

        with pytest.raises(ParseError, match="invalid schedule"):
            build_schedule(text, Region.KIROVOHRAD, NOW)


class TestExtractToken:
    def test_the_token_is_read_from_the_page(self, page: str) -> None:
        assert extract_token(page) == "abc123token"

    def test_a_double_quoted_token_is_read(self) -> None:
        assert extract_token('ajaxToken: "x1y2",') == "x1y2"

    def test_a_page_without_the_token_is_a_parse_error(self) -> None:
        with pytest.raises(ParseError, match="no ajax token"):
            extract_token("<html></html>")


class TestService:
    async def test_the_service_posts_the_token_it_found_with_the_ajax_headers(
        self, page: str, graphs: str
    ) -> None:
        http = PostHttp({"*": graphs}, pages={PAGE_URL: page})

        await KirovohradService(http, lambda: NOW).scrape(Region.KIROVOHRAD)

        assert sorted(http.urls) == sorted([PAGE_URL, GRAPHS_URL])
        ((url, data, headers),) = http.posts
        assert (url, data) == (GRAPHS_URL, {"ajax": 1, "token": "abc123token"})
        assert headers == {"X-Requested-With": "XMLHttpRequest", "Referer": PAGE_URL}

    async def test_the_schedule_is_filed_under_today_and_stamped_with_the_clock(
        self, page: str, graphs: str
    ) -> None:
        http = PostHttp({"*": graphs}, pages={PAGE_URL: page})

        result = await KirovohradService(http, lambda: NOW).scrape(Region.KIROVOHRAD)

        assert result.schedule is not None
        assert list(result.schedule.days) == [TODAY]
        assert result.schedule.updated_at == NOW

    async def test_the_result_says_the_source_names_no_day(
        self, page: str, graphs: str
    ) -> None:
        http = PostHttp({"*": graphs}, pages={PAGE_URL: page})

        result = await KirovohradService(http, lambda: NOW).scrape(Region.KIROVOHRAD)

        assert result.dated is False

    async def test_a_page_without_the_token_fails_before_the_post(self) -> None:
        http = PostHttp(pages={PAGE_URL: "ajaxToken;"})

        with pytest.raises(ParseError, match="no ajax token"):
            await KirovohradService(http, lambda: NOW).scrape(Region.KIROVOHRAD)

        assert http.posts == []
