import json
from datetime import date, datetime
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from app.regions import Region
from app.schedules import QUEUES, UNKNOWN_DAY
from app.scrapers import ParseError, intervals_to_slots
from app.scrapers.sumyoblenergo import SumyService
from app.scrapers.sumyoblenergo.constants import (
    BASE_URL,
    FIRST_BOX_X,
    NEWS_URLS,
)
from app.scrapers.sumyoblenergo.methods import (
    glyphs,
    image_path,
    latest_posts,
    parse_news,
    read_digit,
    read_interval,
    read_table,
)
from app.utils.dates import TIMEZONE
from tests.support.fixtures import load_fixture
from tests.support.http import ImageHttp

FIXTURES = Path(__file__).parents[3] / "fixtures"
CURRENT = datetime(2026, 12, 16, 23, 0, tzinfo=TIMEZONE)
TODAY = CURRENT.date()
TOMORROW = date(2026, 12, 17)


def table_png(name: str = "tomorrow") -> bytes:
    """`today` — вузька таблиця з прочерками, `tomorrow` — без них."""
    return (FIXTURES / f"sumyoblenergo_{name}.png").read_bytes()


def news() -> str:
    return load_fixture("sumyoblenergo_news.html")


def painted(png: bytes, box: tuple[int, int, int, int], colour: str) -> bytes:
    image = Image.open(BytesIO(png)).convert("RGB")
    ImageDraw.Draw(image).rectangle(box, fill=colour)
    out = BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def news_page(posts: list[dict[str, object]], rows: str = "") -> str:
    """Сторінка новин у вигляді, в якому Next.js кладе дані в скрипти."""
    items = json.dumps({"data": posts}, ensure_ascii=False)
    chunks = (f'1:{{"newsItems":{items}}}\n', rows)
    return "<html>" + "".join(
        f"<script>self.__next_f.push({json.dumps([1, chunk])})</script>"
        for chunk in chunks
    )


def post(
    content: str, category: str = "ГПВ", day: str = "2026-12-16"
) -> dict[str, object]:
    return {
        "date": day,
        "createdAt": "2026-12-16T18:00:00Z",
        "updatedAt": "2026-12-16T18:00:00Z",
        "categories": [{"name": category}],
        "content": {"content": content},
    }


class TestReadTable:
    def test_reads_the_boxes_of_every_queue(self) -> None:
        queues = read_table(table_png())

        assert list(queues) == list(QUEUES)
        assert queues["1.1"] == intervals_to_slots("18:00-22:00")
        assert queues["1.2"] == intervals_to_slots("16:00-20:00, 22:00-00:00")
        assert queues["6.2"] == intervals_to_slots("20:00-00:00")

    def test_a_row_with_a_dash_has_no_outages(self) -> None:
        queues = read_table(table_png("today"))

        assert queues["1.1"] == queues["1.2"] == queues["2.1"] == "1" * 48
        assert queues["2.2"] == intervals_to_slots("22:00-00:00")
        assert queues["6.2"] == intervals_to_slots("08:00-10:00")

    def test_a_row_without_boxes_or_a_dash_stays_unknown(self) -> None:
        png = painted(table_png(), (192, 226, 737, 352), "navy")

        assert read_table(png)["1.1"] == UNKNOWN_DAY

    def test_a_table_without_a_single_box_is_a_layout_change(self) -> None:
        image = Image.open(BytesIO(table_png())).convert("RGB")
        draw = ImageDraw.Draw(image)
        for x in range(FIRST_BOX_X, image.width - 60, 272):
            draw.rectangle((x, 226, x + 250, 1786), fill="navy")
        out = BytesIO()
        image.save(out, format="PNG")

        with pytest.raises(ParseError, match="layout changed"):
            read_table(out.getvalue())

    def test_a_spoilt_digit_is_not_guessed(self) -> None:
        x, y = FIRST_BOX_X + 30, 260
        png = painted(table_png(), (x, y, x + 8, y + 12), "black")

        with pytest.raises(ParseError):
            read_table(png)

    def test_a_box_of_the_other_row_colour_is_a_parse_error(self) -> None:
        corner = (FIRST_BOX_X + 1, 241, FIRST_BOX_X + 3, 250)
        png = painted(table_png(), corner, "#fff9cd")

        with pytest.raises(ParseError, match="other row colour"):
            read_table(png)

    def test_another_size_is_a_parse_error(self) -> None:
        out = BytesIO()
        Image.new("RGB", (940, 788)).save(out, format="PNG")

        with pytest.raises(ParseError, match="unexpected table image size"):
            read_table(out.getvalue())

    def test_a_picture_without_the_grid_is_a_parse_error(self) -> None:
        out = BytesIO()
        Image.new("RGB", (780, 1862), "navy").save(out, format="PNG")

        with pytest.raises(ParseError, match="grid lines"):
            read_table(out.getvalue())

    def test_a_line_that_splits_a_row_is_a_parse_error(self) -> None:
        png = painted(table_png(), (40, 260, 737, 261), "white")

        with pytest.raises(ParseError, match="unexpected table rows"):
            read_table(png)


class TestGlyphs:
    def test_a_blank_line_has_no_glyphs(self) -> None:
        assert glyphs(Image.new("L", (40, 30), 255)) == []

    def test_a_line_with_the_wrong_number_of_glyphs_is_a_parse_error(self) -> None:
        line = Image.new("RGB", (240, 100), "white")
        ImageDraw.Draw(line).rectangle((10, 20, 17, 40), fill="black")

        with pytest.raises(ParseError, match="got 1 glyphs"):
            read_interval(line, 0, 0)

    def test_a_glyph_of_another_size_is_a_parse_error(self) -> None:
        with pytest.raises(ParseError, match="unexpected glyph size"):
            read_digit(Image.new("L", (5, 5), 0))


class TestNews:
    def test_a_long_text_is_taken_from_its_own_row(self) -> None:
        posts = latest_posts(parse_news(news()), TODAY)

        assert set(posts) == {TODAY, TOMORROW}
        assert all(image_path(post) for post in posts.values())

    def test_yesterdays_posts_are_not_read(self) -> None:
        assert latest_posts(parse_news(news()), date(2026, 12, 18)) == {}

    def test_a_text_row_that_is_missing_is_a_parse_error(self) -> None:
        with pytest.raises(ParseError, match="text row"):
            parse_news(news_page([post("$7f")]))

    def test_a_broken_list_is_a_parse_error(self) -> None:
        html = (
            "<script>self.__next_f.push("
            + json.dumps([1, '1:{"newsItems":{broken'])
            + ")</script>"
        )

        with pytest.raises(ParseError, match="unreadable news list"):
            parse_news(html)

    def test_other_categories_are_not_schedules(self) -> None:
        assert parse_news(news_page([post("<p>x</p>", category="Фото тижня")])) == []

    def test_two_images_in_a_post_are_a_parse_error(self) -> None:
        text = "".join(
            f'<img src="/uploads/public/news/{char * 32}.png">' for char in "ab"
        )

        with pytest.raises(ParseError, match="several images"):
            image_path(parse_news(news_page([post(text)]))[0])

    def test_a_post_without_an_image_has_no_path(self) -> None:
        assert image_path(parse_news(news_page([post("<p>text</p>")]))[0]) is None

    def test_a_page_without_the_list_is_a_parse_error(self) -> None:
        with pytest.raises(ParseError, match="news list not found"):
            parse_news("<html></html>")


class TestService:
    async def test_reads_both_days_from_the_latest_posts(self) -> None:
        paths = {
            f"{BASE_URL}{image_path(post)}": table_png()
            for post in latest_posts(parse_news(news()), TODAY).values()
        }
        http = ImageHttp(dict.fromkeys(NEWS_URLS, news()), paths)

        result = await SumyService(http, lambda: CURRENT).scrape(Region.SUMY)

        assert result.schedule is not None
        assert set(result.schedule.days) == {TODAY, TOMORROW}

    async def test_a_post_without_a_table_leaves_that_day_unpublished(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        page = news_page([post("<p>text</p>", day="2026-12-16")])
        http = ImageHttp(dict.fromkeys(NEWS_URLS, page), {})

        result = await SumyService(http, lambda: CURRENT).scrape(Region.SUMY)

        assert result.schedule is None
        assert "has no table" in caplog.text

    async def test_no_posts_for_these_days_is_a_check_without_a_schedule(
        self,
    ) -> None:
        later = datetime(2026, 12, 20, tzinfo=TIMEZONE)
        http = ImageHttp(dict.fromkeys(NEWS_URLS, news()), {})

        result = await SumyService(http, lambda: later).scrape(Region.SUMY)

        assert result.schedule is None
