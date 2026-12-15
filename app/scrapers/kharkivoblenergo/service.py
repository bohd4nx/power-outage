import asyncio

from app.notices import most_urgent
from app.regions import Region
from app.scrapers import HttpProvider, ScrapeResult, schedule_from_posts
from app.scrapers.kharkivoblenergo.constants import NEWS_MARKER, POST_MARKER, SOURCE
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


class KharkivService(HttpProvider):
    source = SOURCE
    regions = (Region.KHARKIV,)

    async def read_posts(self, items: list[NewsItem]) -> list[tuple[NewsItem, str]]:
        pages = await asyncio.gather(
            *(self.http.get_page(item.url, POST_MARKER) for item in items)
        )
        return [
            (item, post_body(page)) for item, page in zip(items, pages, strict=True)
        ]

    async def scrape(self, region: Region) -> ScrapeResult:
        current = self.clock()
        pages = await asyncio.gather(
            *(self.http.get_page(url, NEWS_MARKER) for url in news_urls())
        )
        news = list(
            {item.url: item for page in pages for item in parse_news(page)}.values()
        )
        schedules, alerts = await asyncio.gather(
            self.read_posts(schedule_items(news, current)),
            self.read_posts(alert_items(news, current)),
        )
        result = schedule_from_posts(
            region, parse_posts(schedules, current), current.date()
        )
        alert = parse_alert(alerts, region, current)
        notice = most_urgent([n for n in (alert, result.notice) if n])
        return ScrapeResult(schedule=result.schedule, notice=notice)
