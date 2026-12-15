import asyncio
import re
from dataclasses import replace
from datetime import date, datetime, timedelta
from functools import partial

import pytest
from selectolax.lexbor import LexborHTMLParser

from app.regions import Region
from app.scrapers import (
    DayPost,
    ParseError,
    PostSite,
    PostsService,
    SourceUnavailableError,
    day_post,
    linked_posts,
)
from app.utils.dates import TIMEZONE
from app.utils.text import text_of
from tests.support.constants import NOW, TODAY, TOMORROW
from tests.support.http import FakeHttp

URL = "https://operator.test"
LINK = re.compile(r'href="(/p/(\d+)-x)"')


def parse_article(html: str, current: datetime) -> DayPost | None:
    tree = LexborHTMLParser(html)
    heading, body, published = (
        tree.css_first(selector) for selector in ("h1", ".body", ".published")
    )
    if heading is None or body is None or published is None:
        raise ParseError("post layout changed: no heading, text or publication time")
    day, month, year, hour, minute = re.findall(r"\d+", published.text())
    stamp = datetime(
        int(year), int(month), int(day), int(hour), int(minute), tzinfo=TIMEZONE
    )
    return day_post(text_of(heading), text_of(body), stamp, current)


SITE = PostSite(
    source="operator",
    region=Region.CHERKASY,
    url=URL,
    index_marker="/p/",
    post_marker="class='body'",
    find=partial(linked_posts, LINK),
    parse=parse_article,
)


def article(
    heading: str, published: str = "15.11.2026 20:58", queue: str = "1.1"
) -> str:
    return (
        f"<h1>{heading}</h1><div class='body'>Діють відключення. "
        f"Години відсутності: {queue} 00:00-01:00</div>"
        f"<span class='published'>{published}</span>"
    )


def index(*days: int) -> str:
    return "/p/ " + " ".join(f'<a href="/p/{day}-x"></a>' for day in days)


TWO_DAYS = {
    URL: index(16, 17),
    f"{URL}/p/16-x": article("ГПВ на 16 листопада"),
    f"{URL}/p/17-x": article("ГПВ на 17 листопада", "15.11.2026 22:00"),
}


class OverlappingHttp(FakeHttp):
    """Сторінки дописів не віддаються, доки не почалися запити до всіх; остання
    віддається першою.
    """

    def __init__(self, pages: dict[str, str], posts: int, broken: str = "") -> None:
        super().__init__(pages)
        self.posts = posts
        self.broken = broken
        self.started: list[str] = []
        self.all_started = asyncio.Event()
        self.last_done = asyncio.Event()

    async def get_page(self, url: str, marker: str) -> str:
        if url == URL:
            return await super().get_page(url, marker)
        self.started.append(url)
        if len(self.started) == self.posts:
            self.all_started.set()
        await asyncio.wait_for(self.all_started.wait(), timeout=1)
        if url != self.started[-1]:
            await asyncio.wait_for(self.last_done.wait(), timeout=1)
        else:
            self.last_done.set()
        if url == self.broken:
            raise SourceUnavailableError(f"{url}: HTTP 500")
        return await super().get_page(url, marker)


class TestPostsConcurrency:
    async def test_post_pages_are_fetched_concurrently(self) -> None:
        http = OverlappingHttp(TWO_DAYS, posts=2)

        await PostsService(http, SITE, lambda: NOW).scrape(Region.CHERKASY)

        assert http.started == [f"{URL}/p/16-x", f"{URL}/p/17-x"]

    async def test_the_order_in_which_pages_complete_does_not_matter(self) -> None:
        sequential = await PostsService(FakeHttp(TWO_DAYS), SITE, lambda: NOW).scrape(
            Region.CHERKASY
        )

        overlapping = await PostsService(
            OverlappingHttp(TWO_DAYS, posts=2), SITE, lambda: NOW
        ).scrape(Region.CHERKASY)

        assert overlapping == sequential

    async def test_a_failing_page_fails_the_region(self) -> None:
        http = OverlappingHttp(TWO_DAYS, posts=2, broken=f"{URL}/p/17-x")

        with pytest.raises(SourceUnavailableError, match="HTTP 500"):
            await PostsService(http, SITE, lambda: NOW).scrape(Region.CHERKASY)


class TestPostsService:
    async def test_builds_the_schedule_and_the_notice_from_the_posts(self) -> None:
        http = FakeHttp(
            {
                URL: index(16, 17),
                f"{URL}/p/16-x": article("ГПВ на 16 листопада"),
                f"{URL}/p/17-x": article("ГПВ на 17 листопада", "15.11.2026 22:00"),
            }
        )

        result = await PostsService(http, SITE, lambda: NOW).scrape(Region.CHERKASY)

        assert http.urls == [URL, f"{URL}/p/16-x", f"{URL}/p/17-x"]
        assert result.schedule is not None
        assert result.schedule.region is Region.CHERKASY
        assert set(result.schedule.days) == {TODAY, TOMORROW}
        assert result.notice is not None
        assert result.notice.text == "Діють відключення."

    async def test_the_index_is_read_from_index_url_and_posts_from_url(self) -> None:
        feed = f"{URL}/feed?page=1"
        http = FakeHttp(
            {feed: index(16), f"{URL}/p/16-x": article("ГПВ на 16 листопада")}
        )

        result = await PostsService(
            http, replace(SITE, index_url=feed), lambda: NOW
        ).scrape(Region.CHERKASY)

        assert http.urls == [feed, f"{URL}/p/16-x"]
        assert result.schedule is not None

    async def test_posts_found_only_on_a_further_index_page_are_read(self) -> None:
        first, second = f"{URL}/feed?page=1", f"{URL}/feed?page=2"
        http = FakeHttp(
            {
                first: index(16),
                second: index(17),
                f"{URL}/p/16-x": article("ГПВ на 16 листопада"),
                f"{URL}/p/17-x": article("ГПВ на 17 листопада"),
            }
        )
        site = replace(SITE, index_url=first, more_index_urls=(second,))

        result = await PostsService(http, site, lambda: NOW).scrape(Region.CHERKASY)

        assert set(http.urls) == {first, second, f"{URL}/p/16-x", f"{URL}/p/17-x"}
        assert result.schedule is not None
        assert set(result.schedule.days) == {TODAY, TOMORROW}

    async def test_exposes_the_site_source_and_region(self) -> None:
        service = PostsService(FakeHttp(), SITE)

        assert (service.source, service.regions) == ("operator", (Region.CHERKASY,))

    async def test_the_newest_of_several_posts_for_a_day_wins(self) -> None:
        http = FakeHttp(
            {
                URL: index(16),
                f"{URL}/p/16-x": article("ГПВ на 16 листопада", queue="1.2"),
                f"{URL}/p/16-y": article(
                    "ГПВ на 16 листопада", "15.11.2026 23:30", queue="2.1"
                ),
            }
        )
        site = replace(SITE, find=lambda page, current: ["/p/16-x", "/p/16-y"])

        result = await PostsService(http, site, lambda: NOW).scrape(Region.CHERKASY)

        assert result.schedule is not None
        assert list(result.schedule.days[TODAY]) == ["2.1"]

    async def test_drops_a_post_of_another_month_with_the_same_day_number(self) -> None:
        http = FakeHttp(
            {
                URL: index(16),
                f"{URL}/p/16-x": article("ГПВ на 16 грудня"),
            }
        )

        result = await PostsService(http, SITE, lambda: NOW).scrape(Region.CHERKASY)

        assert (result.schedule, result.notice) == (None, None)

    async def test_keeps_this_months_post_when_another_months_shares_its_number(
        self,
    ) -> None:
        http = FakeHttp(
            {
                URL: index(16),
                f"{URL}/p/16-x": article("ГПВ на 16 листопада"),
                f"{URL}/p/16-z": article("ГПВ на 16 грудня", "15.11.2026 23:59"),
            }
        )
        site = replace(SITE, find=lambda page, current: ["/p/16-x", "/p/16-z"])

        result = await PostsService(http, site, lambda: NOW).scrape(Region.CHERKASY)

        assert result.schedule is not None
        assert set(result.schedule.days) == {TODAY}
        assert result.schedule.updated_at == NOW.replace(day=15, hour=20, minute=58)

    async def test_an_index_without_posts_is_a_check_of_a_source_with_no_schedule(
        self,
    ) -> None:
        http = FakeHttp({URL: "/p/ nothing here"})

        result = await PostsService(http, SITE, lambda: NOW).scrape(Region.CHERKASY)

        assert (result.schedule, result.notice) == (None, None)
        assert http.urls == [URL]

    async def test_posts_none_of_which_is_a_schedule_are_a_layout_change(self) -> None:
        http = FakeHttp(
            {
                URL: index(16),
                f"{URL}/p/16-x": "<h1>Новина 16 листопада</h1>"
                "<div class='body'>без черг</div>"
                "<span class='published'>15.11.2026 10:00</span>",
            }
        )

        with pytest.raises(ParseError, match="none lists queues"):
            await PostsService(http, SITE, lambda: NOW).scrape(Region.CHERKASY)

    async def test_a_post_with_a_changed_layout_is_a_parse_error(self) -> None:
        http = FakeHttp({URL: index(16), f"{URL}/p/16-x": "<div class='body'>x</div>"})

        with pytest.raises(ParseError, match="layout changed"):
            await PostsService(http, SITE, lambda: NOW).scrape(Region.CHERKASY)


class TestPostsNoticeDay:
    @pytest.mark.parametrize(
        ("clock", "expected"),
        [
            pytest.param(NOW, TOMORROW, id="now"),
            pytest.param(
                NOW + timedelta(days=1), TOMORROW + timedelta(days=1), id="a-day-later"
            ),
        ],
    )
    async def test_a_relative_day_in_the_post_is_counted_from_the_clock(
        self, clock: datetime, expected: date
    ) -> None:
        post = article("ГПВ на 17 листопада").replace(
            "відключення.", "відключення завтра."
        )
        http = FakeHttp({URL: index(17), f"{URL}/p/17-x": post})

        result = await PostsService(http, SITE, lambda: clock).scrape(Region.CHERKASY)

        assert result.notice is not None
        assert result.notice.applies_on == expected
