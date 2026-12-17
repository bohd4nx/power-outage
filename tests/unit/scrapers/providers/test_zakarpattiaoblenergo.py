import json
from datetime import date, datetime, timedelta
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from app.regions import Region
from app.schedules import QUEUES
from app.scrapers import ParseError
from app.scrapers.zakarpattiaoblenergo import ZakarpattiaService, methods
from app.scrapers.zakarpattiaoblenergo.constants import (
    API_URL,
    DATE_BOTTOM,
    DATE_DIGITS_X,
    DATE_TOP,
    FIRST_HOUR_X,
    HALF_OFFSETS,
    LABEL_X,
    ON_COLOR,
    OPTIONS_URL,
    ROW_CENTERS,
)
from app.scrapers.zakarpattiaoblenergo.methods import parse_options, read_image
from app.utils.dates import TIMEZONE
from tests.support.http import ImageHttp

FIXTURES = Path(__file__).parents[3] / "fixtures"
CURRENT = datetime(2026, 12, 16, 12, 0, tzinfo=TIMEZONE)
TODAY = CURRENT.date()
SET_AT = datetime(2026, 12, 15, 21, 9, tzinfo=TIMEZONE)
PATH = "/media/2026/12/6b219800944b1_GPV.png"


def graph_png() -> bytes:
    return (FIXTURES / "zakarpattiaoblenergo_today.png").read_bytes()


def options(value: str) -> str:
    member = {"value": value, "date": "2026-12-15T21:09:52+00:00"}
    return json.dumps({"hydra:member": [member]})


class TestReadImage:
    def test_reads_the_date_and_every_queue(self) -> None:
        day, queues = read_image(graph_png(), SET_AT)

        assert day == TODAY
        assert list(queues) == list(QUEUES)
        assert queues["1.2"] == "111111111111111111111111112222221111111122222111"

    def test_a_date_that_does_not_fit_the_upload_is_not_believed(self) -> None:
        with pytest.raises(ParseError, match="does not fit"):
            read_image(graph_png(), SET_AT - timedelta(days=30))

    def test_another_row_colour_is_a_layout_change(self) -> None:
        image = Image.open(BytesIO(graph_png())).convert("RGB")
        image.putpixel((LABEL_X, ROW_CENTERS[0]), (0, 0, 0))
        out = BytesIO()
        image.save(out, format="PNG")

        with pytest.raises(ParseError, match="layout changed"):
            read_image(out.getvalue(), SET_AT)

    def test_another_size_is_a_parse_error(self) -> None:
        out = BytesIO()
        Image.new("RGB", (100, 100)).save(out, format="PNG")

        with pytest.raises(ParseError, match="expected"):
            read_image(out.getvalue(), SET_AT)


def edited(box: tuple[int, int, int, int], colour: tuple[int, int, int]) -> bytes:
    image = Image.open(BytesIO(graph_png())).convert("RGB")
    ImageDraw.Draw(image).rectangle(box, fill=colour)
    out = BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


class TestLayoutChanges:
    def test_a_cell_of_a_third_colour_is_a_parse_error(self) -> None:
        x = FIRST_HOUR_X + HALF_OFFSETS[0]
        y = ROW_CENTERS[0]

        with pytest.raises(ParseError, match="unexpected cell color"):
            read_image(edited((x - 2, y - 2, x + 2, y + 2), (0, 0, 0)), SET_AT)

    def test_a_missing_date_digit_is_a_parse_error(self) -> None:
        x = DATE_DIGITS_X[0]
        box = (x - 1, DATE_TOP - 1, x + 12, DATE_BOTTOM + 1)

        with pytest.raises(ParseError, match="no digit"):
            read_image(edited(box, ON_COLOR), SET_AT)

    def test_a_header_without_the_time_labels_is_a_parse_error(self) -> None:
        with pytest.raises(ParseError, match="do not show every digit"):
            read_image(edited((200, 50, 2010, 118), ON_COLOR), SET_AT)

    def test_a_date_that_is_no_day_is_a_parse_error(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(methods, "read_digit", lambda glyph, templates: "9")

        with pytest.raises(ParseError, match="no such day"):
            read_image(graph_png(), SET_AT)


class TestOptions:
    def test_the_upload_time_is_kyiv_time(self) -> None:
        (option,) = parse_options(options(PATH))

        assert option.set_at.isoformat() == "2026-12-15T21:09:52+02:00"

    def test_an_empty_value_is_no_image(self) -> None:
        assert parse_options(options("")) == []


class TestService:
    async def test_reads_the_shown_image(self) -> None:
        http = ImageHttp(
            {OPTIONS_URL: options(PATH)}, {f"{API_URL}{PATH}": graph_png()}
        )

        result = await ZakarpattiaService(http, lambda: CURRENT).scrape(
            Region.ZAKARPATTIA
        )

        assert result.schedule is not None
        assert list(result.schedule.days) == [TODAY]

    async def test_yesterdays_image_is_not_served(self) -> None:
        http = ImageHttp(
            {OPTIONS_URL: options(PATH)}, {f"{API_URL}{PATH}": graph_png()}
        )
        later = CURRENT + timedelta(days=1)

        result = await ZakarpattiaService(http, lambda: later).scrape(
            Region.ZAKARPATTIA
        )

        assert result.schedule is None
        assert later.date() == date(2026, 12, 17)
