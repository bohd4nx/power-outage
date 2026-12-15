from datetime import date, datetime
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from app.regions import Region
from app.schedules import QUEUES, SLOTS_PER_DAY
from app.scrapers import JSON_HEADERS, ParseError
from app.scrapers.volynoblenergo import VolynService
from app.scrapers.volynoblenergo.constants import (
    API_URL,
    COLUMN_STEP,
    FIRST_COLUMN_X,
    FIRST_ROW_Y,
    GRAPHS_URL,
)
from app.scrapers.volynoblenergo.methods import (
    build_schedule,
    latest_graphs,
    read_image,
)
from app.utils.dates import TIMEZONE
from tests.support.fixtures import load_fixture
from tests.support.http import ImageHttp

FIXTURES = Path(__file__).parents[3] / "fixtures"
CURRENT = datetime(2026, 11, 22, 21, 0, tzinfo=TIMEZONE)
TODAY = CURRENT.date()
TOMORROW = date(2026, 11, 23)
TODAY_URL = f"{API_URL}/media/2026/11/6b031ccf32e05_GPV.png"
TOMORROW_URL = f"{API_URL}/media/2026/11/6b034d0d3556a_GPV.png"


def today_png() -> bytes:
    return (FIXTURES / "volynoblenergo_today.png").read_bytes()


def tomorrow_png() -> bytes:
    return (FIXTURES / "volynoblenergo_tomorrow.png").read_bytes()


def graphs() -> str:
    return load_fixture("volynoblenergo_graphs.json")


def with_cell(png: bytes, colour: tuple[int, int, int]) -> bytes:
    image = Image.open(BytesIO(png)).convert("RGB")
    image.putpixel((FIRST_COLUMN_X + COLUMN_STEP * 3, FIRST_ROW_Y[0]), colour)
    out = BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


class TestReadImage:
    def test_a_real_image_has_twelve_queues_of_48_slots(self) -> None:
        queues = read_image(today_png())

        assert list(queues) == list(QUEUES)
        assert {len(slots) for slots in queues.values()} == {SLOTS_PER_DAY}

    def test_dark_cells_are_outages_in_both_halves_of_the_day(self) -> None:
        queues = read_image(today_png())

        assert queues["3.1"] == "1" * 42 + "22" + "1" * 4
        assert queues["6.2"] == "1" * 43 + "2" * 5
        assert queues["1.1"] == "1" * SLOTS_PER_DAY

    def test_a_day_with_outages_in_both_halves_reads_every_block(self) -> None:
        queues = read_image(tomorrow_png())

        assert queues["1.1"] == "1" * 12 + "2" * 4 + "1" * 14 + "2" * 7 + "1" * 11
        assert (
            queues["5.2"]
            == queues["6.1"]
            == "1" * 16 + "2" * 7 + "1" * 14 + "2" * 7 + "1" * 4
        )

    def test_not_an_image_is_a_parse_error(self) -> None:
        with pytest.raises(ParseError, match="unreadable"):
            read_image(b"\x89PNG not really")

    def test_another_size_is_a_parse_error(self) -> None:
        out = BytesIO()
        Image.new("RGB", (100, 100)).save(out, format="PNG")

        with pytest.raises(ParseError, match="expected"):
            read_image(out.getvalue())

    def test_an_image_over_the_pixel_limit_is_a_parse_error(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 1)

        with pytest.raises(ParseError, match="unreadable"):
            read_image(today_png())

    def test_a_cell_of_a_third_colour_is_a_layout_change(self) -> None:
        with pytest.raises(ParseError, match="layout changed"):
            read_image(with_cell(today_png(), (255, 255, 255)))


class TestLatestGraphs:
    def test_takes_the_newest_image_of_today_and_tomorrow(self) -> None:
        found = latest_graphs(graphs(), TODAY)

        assert {day: graph.image.url for day, graph in found.items()} == {
            TOMORROW: "/media/2026/11/6b034d0d3556a_GPV.png",
            TODAY: "/media/2026/11/6b031ccf32e05_GPV.png",
        }

    def test_a_day_in_the_past_is_not_read(self) -> None:
        assert latest_graphs(graphs(), date(2026, 11, 24)) == {}

    def test_not_a_list_is_a_parse_error(self) -> None:
        with pytest.raises(ParseError):
            latest_graphs("{}", TODAY)

    @pytest.mark.parametrize("value", ['"not-a-date"', "20261122", "null"])
    def test_a_graph_day_that_is_not_a_date_is_a_parse_error(self, value: str) -> None:
        text = graphs().replace('"2026-11-23T00:00:00+00:00"', value, 1)

        with pytest.raises(ParseError):
            latest_graphs(text, TODAY)


class TestBuildSchedule:
    def test_nothing_published_gives_no_schedule(self) -> None:
        assert build_schedule({}, Region.VOLYN) is None

    def test_both_days_are_served_and_the_upload_time_is_kyiv_time(self) -> None:
        found = latest_graphs(graphs(), TODAY)
        images = {
            TODAY: (today_png(), found[TODAY]),
            TOMORROW: (tomorrow_png(), found[TOMORROW]),
        }

        schedule = build_schedule(images, Region.VOLYN)

        assert schedule is not None
        assert list(schedule.days) == [TODAY, TOMORROW]
        assert schedule.updated_at.isoformat() == "2026-11-22T22:14:05+02:00"


class TestService:
    async def test_downloads_only_the_newest_image_of_each_day(self) -> None:
        http = ImageHttp(
            {GRAPHS_URL: graphs()},
            {TODAY_URL: today_png(), TOMORROW_URL: tomorrow_png()},
        )

        result = await VolynService(http, lambda: CURRENT).scrape(Region.VOLYN)

        assert result.schedule is not None
        assert set(result.schedule.days) == {TODAY, TOMORROW}
        assert result.notice is None
        assert sorted(http.urls) == sorted([GRAPHS_URL, TODAY_URL, TOMORROW_URL])
        assert http.headers[GRAPHS_URL] == JSON_HEADERS

    async def test_an_empty_archive_is_a_successful_check_without_a_schedule(
        self,
    ) -> None:
        http = ImageHttp({GRAPHS_URL: "[]"}, {})

        result = await VolynService(http, lambda: CURRENT).scrape(Region.VOLYN)

        assert result.schedule is None
