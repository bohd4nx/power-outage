from datetime import date, datetime

import pytest

from app.notices import NoticeKind
from app.regions import Region
from app.schedules import QUEUES
from app.scrapers import ParseError
from app.scrapers.kharkivoblenergo import KharkivService
from app.scrapers.kharkivoblenergo.constants import NEWS_URL
from app.scrapers.kharkivoblenergo.methods import (
    alert_items,
    news_urls,
    parse_alert,
    parse_news,
    parse_posts,
    post_body,
    schedule_items,
)
from app.scrapers.kharkivoblenergo.schemas import NewsItem
from app.utils.dates import TIMEZONE
from tests.support.fixtures import load_fixture
from tests.support.http import FakeHttp

CURRENT = datetime(2026, 11, 30, 10, 0, tzinfo=TIMEZONE)
TODAY = date(2026, 11, 30)
POST_URL = "https://www.oblenergo.kharkiv.ua/uk/node/13883517"
POST_TITLE = (
    "У Харківській області 30 листопада діятимуть графіки погодинних відключень"
)
ALERT_TITLE = "УВАГА! НА ХАРКІВЩИНІ ЗАСТОСОВАНО ГРАФІКИ АВАРІЙНИХ ВІДКЛЮЧЕНЬ!"

# 1.1: 01:00-04:30, 11:30-15:00, 18:30-20:00, 22:00-24:00
QUEUE_1_1 = "".join(
    "2"
    if any(start <= slot < end for start, end in ((2, 9), (23, 30), (37, 40), (44, 48)))
    else "1"
    for slot in range(48)
)


def row(title: str, day: str, node: int) -> str:
    return (
        '<table><tr><td class="views-field-field-datanews"><div>'
        f'<time datetime="{day}T12:00:00Z">x</time>'
        f'<br><a href="/uk/node/{node}">{title}</a></div></td></tr></table>'
    )


def post(body: str) -> str:
    return f'<article><div class="field--name-body">{body}</div></article>'


class Site(FakeHttp):
    """Стрічка новин на кожну її сторінку й дописи за адресою."""

    def __init__(self, news: str, posts: dict[str, str]) -> None:
        super().__init__()
        self.news = news
        self.posts = posts

    def body(self, url: str) -> str:
        self.urls.append(url)
        return self.news if url.startswith(NEWS_URL) else self.posts[url]


@pytest.fixture
def news() -> str:
    return load_fixture("kharkivoblenergo_news.html")


@pytest.fixture
def real_post() -> str:
    return load_fixture("kharkivoblenergo_post.html")


class TestNewsUrls:
    def test_every_page_of_the_feed_is_asked_for_with_a_cache_buster(self) -> None:
        urls = news_urls()

        assert len(urls) == 2
        assert all(url.startswith(NEWS_URL) and "&_=" in url for url in urls)
        assert [url.split("page=")[1][0] for url in urls] == ["0", "1"]


class TestParseNews:
    def test_the_real_feed_gives_titles_links_and_days(self, news: str) -> None:
        items = parse_news(news)

        assert items[0] == NewsItem(
            title=POST_TITLE,
            url=POST_URL,
            day=date(2026, 11, 29),
        )

    def test_news_without_outages_in_the_title_is_skipped(self, news: str) -> None:
        titles = [item.title for item in parse_news(news)]

        assert all("відключен" in title for title in titles)

    def test_a_cell_without_a_link_is_skipped(self) -> None:
        html = (
            '<table><tr><td class="views-field-field-datanews">'
            '<time datetime="2026-11-29T12:00:00Z">x</time></td></tr></table>'
        )

        assert parse_news(html) == []

    def test_a_repeated_post_is_listed_once(self) -> None:
        html = row("ГПВ, відключення", "2026-11-29", 1) + row(
            "ГПВ, відключення", "2026-11-29", 1
        )

        assert len(parse_news(html)) == 1

    def test_a_date_that_is_not_a_date_is_a_parse_error(self) -> None:
        with pytest.raises(ParseError, match="Kharkiv news date"):
            parse_news(row("Відключення", "вчора", 1))


class TestSchedulePosts:
    def test_only_the_posts_for_today_and_tomorrow_are_read(self, news: str) -> None:
        items = schedule_items(parse_news(news), CURRENT)

        assert [item.url for item in items] == [POST_URL]

    def test_the_post_for_the_day_before_is_not_read(self, news: str) -> None:
        later = CURRENT.replace(day=29)

        assert len(schedule_items(parse_news(news), later)) == 2

    def test_the_real_post_gives_twelve_sub_queues(self, real_post: str) -> None:
        item = NewsItem(
            title=POST_TITLE,
            url=POST_URL,
            day=date(2026, 11, 29),
        )

        (day,) = parse_posts([(item, post_body(real_post))], CURRENT)

        assert day is not None
        assert day.day == TODAY
        assert list(day.queues) == list(QUEUES)
        assert day.queues["1.1"] == QUEUE_1_1
        assert day.intro.startswith("За вказівкою НЕК")

    def test_the_sidebar_blocks_with_the_same_class_are_not_the_post(
        self, real_post: str
    ) -> None:
        assert "Банер збоку" not in post_body(real_post)

    def test_a_page_without_the_post_is_a_parse_error(self) -> None:
        with pytest.raises(ParseError, match="no body"):
            post_body("<html><div class='field--name-body'>x</div></html>")

    def test_an_unaligned_interval_is_a_parse_error(self, real_post: str) -> None:
        item = NewsItem(title="ГПВ 30 листопада, відключення", url=POST_URL, day=TODAY)

        with pytest.raises(ParseError):
            parse_posts(
                [(item, post_body(real_post.replace("01:00-04:30", "01:10-04:30")))],
                CURRENT,
            )


class TestAlert:
    def item(self, title: str = ALERT_TITLE, day: date = TODAY) -> NewsItem:
        return NewsItem(title=title, url=POST_URL, day=day)

    def test_an_emergency_schedule_post_is_read(self) -> None:
        assert alert_items([self.item()], CURRENT) == [self.item()]

    def test_the_explainer_is_not_an_alert(self) -> None:
        item = self.item("Чому застосовуються графіки аварійних відключень")

        assert alert_items([item], CURRENT) == []

    def test_a_post_older_than_yesterday_is_not_an_alert(self) -> None:
        assert alert_items([self.item(day=date(2026, 11, 28))], CURRENT) == []

    def test_it_becomes_an_accident_notice(self) -> None:
        notice = parse_alert([(self.item(), "Діють ГАВ.")], Region.KHARKIV, CURRENT)

        assert notice is not None
        assert notice.kinds == [NoticeKind.ACCIDENT]

    def test_a_cancelled_emergency_schedule_is_not_an_announcement(self) -> None:
        assert (
            parse_alert([(self.item(), "ГАВ скасовано.")], Region.KHARKIV, CURRENT)
            is None
        )


class TestService:
    async def test_the_feed_and_the_post_give_the_schedule_and_the_announcement(
        self, news: str, real_post: str
    ) -> None:
        http = Site(news, {POST_URL: real_post})

        result = await KharkivService(http, lambda: CURRENT).scrape(Region.KHARKIV)

        assert result.schedule is not None
        assert result.schedule.region is Region.KHARKIV
        assert result.schedule.days[TODAY]["1.1"] == QUEUE_1_1
        assert result.notice is not None
        assert result.notice.kinds == [NoticeKind.SCHEDULED]
        assert POST_URL in http.urls

    async def test_a_feed_without_schedule_news_is_a_check_with_no_schedule(
        self,
    ) -> None:
        http = Site(row("Ремонт, відключення", "2026-11-29", 1), {})

        result = await KharkivService(http, lambda: CURRENT).scrape(Region.KHARKIV)

        assert (result.schedule, result.notice) == (None, None)

    async def test_news_none_of_which_lists_queues_is_a_layout_change(self) -> None:
        http = Site(
            row("ГПВ 30 листопада, відключення", "2026-11-29", 7),
            {"https://www.oblenergo.kharkiv.ua/uk/node/7": post("<p>Без черг</p>")},
        )

        with pytest.raises(ParseError, match="layout changed"):
            await KharkivService(http, lambda: CURRENT).scrape(Region.KHARKIV)

    async def test_the_service_gives_the_alert_without_a_schedule(self) -> None:
        http = Site(
            row(ALERT_TITLE, "2026-11-30", 7),
            {"https://www.oblenergo.kharkiv.ua/uk/node/7": post("<p>Діють ГАВ.</p>")},
        )

        result = await KharkivService(http, lambda: CURRENT).scrape(Region.KHARKIV)

        assert result.schedule is None
        assert result.notice is not None
        assert result.notice.kinds == [NoticeKind.ACCIDENT]
