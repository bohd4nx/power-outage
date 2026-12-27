from datetime import date, datetime, timedelta
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from app.regions import Region
from app.schedules import QUEUES, UNKNOWN_DAY
from app.scrapers import ParseError, intervals_to_slots
from app.scrapers.chernihivoblenergo import ChernihivService, methods
from app.scrapers.chernihivoblenergo.constants import IMAGE_SIZE, IMAGE_URL
from app.scrapers.chernihivoblenergo.methods import (
    is_quiet,
    normalized,
    open_graph,
    read_card,
    read_day,
    read_graph,
    read_interval,
)
from app.utils.dates import TIMEZONE
from tests.support.http import ImageHttp

FIXTURES = Path(__file__).parents[3] / "fixtures"
CURRENT = datetime(2026, 12, 7, 12, 0, tzinfo=TIMEZONE)
DAY = date(2026, 12, 7)


def graph_jpeg() -> bytes:
    """Справжня зменшена копія 754x1280."""
    return (FIXTURES / "chernihivoblenergo.jpg").read_bytes()


def saved(image: Image.Image) -> bytes:
    out = BytesIO()
    image.save(out, format="JPEG", quality=95)
    return out.getvalue()


def painted(box: tuple[int, int, int, int], colour: str) -> bytes:
    image = Image.open(BytesIO(graph_jpeg())).convert("RGB")
    ImageDraw.Draw(image).rectangle(box, fill=colour)
    return saved(image)


class TestReadGraph:
    def test_reads_the_date_and_every_queue(self) -> None:
        day, queues = read_graph(graph_jpeg())

        assert day == DAY
        assert list(queues) == list(QUEUES)
        assert queues["1.1"] == intervals_to_slots(
            "00:00-02:30, 06:00-09:30, 13:00-16:30"
        )
        assert queues["4.2"] == intervals_to_slots("12:00-16:30, 20:00-00:00")
        assert queues["6.2"] == intervals_to_slots(
            "06:00-09:30, 13:00-16:30, 20:00-00:00"
        )

    def test_a_card_without_predicted_outages_has_power(self) -> None:
        jpeg = (FIXTURES / "chernihivoblenergo_quiet.jpg").read_bytes()

        day, queues = read_graph(jpeg)

        assert day == date(2026, 12, 27)
        assert queues["1.1"] == queues["6.2"] == "1" * 48
        assert queues["3.1"] == intervals_to_slots("16:00-18:00")
        assert queues["4.2"] == intervals_to_slots("18:00-20:00")

    def test_another_shape_is_another_layout(self) -> None:
        with pytest.raises(ParseError, match="another layout"):
            read_graph(saved(Image.new("RGB", (1280, 1280))))

    def test_not_an_image_is_a_parse_error(self) -> None:
        with pytest.raises(ParseError, match="unreadable"):
            read_graph(b"\xff\xd8 not really")

    def test_a_picture_without_a_date_is_a_parse_error(self) -> None:
        with pytest.raises(ParseError, match="no date"):
            read_graph(painted((200, 70, 560, 125), "white"))

    def test_a_missing_card_is_a_layout_change(self) -> None:
        with pytest.raises(ParseError, match="cards not found"):
            read_graph(painted((0, 1000, 753, 1279), "white"))


def card(*boxes: tuple[int, int, int, int]) -> Image.Image:
    """Пласка «картка» з чорними прямокутниками на світлому тлі."""
    image = Image.new("L", (257, 200), 255)
    for box in boxes:
        ImageDraw.Draw(image).rectangle(box, fill=0)
    return image


class TestHelpers:
    def test_a_full_size_picture_is_not_resized(self) -> None:
        image = open_graph(saved(Image.new("RGB", IMAGE_SIZE)))

        assert image.size == IMAGE_SIZE

    def test_an_empty_glyph_is_a_parse_error(self) -> None:
        with pytest.raises(ParseError, match="empty glyph"):
            normalized(Image.new("L", (10, 10), 255))

    def test_a_date_that_is_no_day_is_a_parse_error(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(methods, "read_digit", lambda glyph: "9")

        with pytest.raises(ParseError, match="no such day"):
            read_day(open_graph(graph_jpeg()))

    def test_a_line_with_the_wrong_number_of_glyphs_is_a_parse_error(self) -> None:
        with pytest.raises(ParseError, match="got 1 glyphs"):
            read_interval(card((10, 20, 17, 40)))


class TestReadCard:
    def test_a_card_without_ink_has_no_outages(self) -> None:
        assert read_card(card()) == UNKNOWN_DAY

    def test_a_narrow_blot_is_not_a_line(self) -> None:
        assert read_card(card((5, 20, 15, 32))) == UNKNOWN_DAY

    def test_a_wide_but_low_line_is_a_cut_line(self) -> None:
        with pytest.raises(ParseError, match="cut line"):
            read_card(card((0, 20, 200, 32)))

    def test_intervals_out_of_order_are_a_parse_error(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        answers = iter([("10:00", "12:00"), ("08:00", "09:00")])
        monkeypatch.setattr(methods, "read_interval", lambda line: next(answers))

        with pytest.raises(ParseError, match="out of order"):
            read_card(card((0, 20, 200, 60), (0, 100, 200, 140)))


class TestQuiet:
    def test_a_blank_card_is_not_quiet(self) -> None:
        assert not is_quiet(card())

    def test_another_text_of_the_same_size_is_not_quiet(self) -> None:
        assert not is_quiet(card((0, 0, 270, 157)))


class TestLayout:
    def test_a_light_speck_above_the_name_is_not_the_name(self) -> None:
        image = Image.open(BytesIO(graph_jpeg())).convert("RGB")
        ImageDraw.Draw(image).rectangle((100, 321, 130, 322), fill="white")

        assert read_graph(saved(image)) == read_graph(graph_jpeg())

    def test_a_card_without_a_name_is_a_layout_change(self) -> None:
        image = Image.open(BytesIO(graph_jpeg())).convert("RGB")
        ImageDraw.Draw(image).rectangle((40, 300, 250, 372), fill=(253, 198, 153))

        with pytest.raises(ParseError, match="queue name not found"):
            read_graph(saved(image))

    def test_a_graph_without_a_single_interval_is_a_layout_change(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(methods, "read_card", lambda text: UNKNOWN_DAY)

        with pytest.raises(ParseError, match="no intervals"):
            read_graph(graph_jpeg())


class TestService:
    async def test_serves_the_day_of_the_picture_as_partial(self) -> None:
        http = ImageHttp({}, {IMAGE_URL: graph_jpeg()})

        result = await ChernihivService(http, lambda: CURRENT).scrape(Region.CHERNIHIV)

        assert result.partial
        assert result.schedule is not None
        assert list(result.schedule.days) == [DAY]

    async def test_a_picture_of_another_day_is_not_served(self) -> None:
        http = ImageHttp({}, {IMAGE_URL: graph_jpeg()})
        later = CURRENT + timedelta(days=3)

        result = await ChernihivService(http, lambda: later).scrape(Region.CHERNIHIV)

        assert result.schedule is None
