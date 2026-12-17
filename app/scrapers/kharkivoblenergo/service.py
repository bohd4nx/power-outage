import asyncio

from app.regions import Region
from app.scrapers import HttpProvider, ScrapeResult, schedule_from_posts
from app.scrapers.kharkivoblenergo.constants import NEWS_MARKER, POST_MARKER, SOURCE
from app.scrapers.kharkivoblenergo.methods import (
    news_urls,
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
            *(self.client.get_page(item.url, POST_MARKER) for item in items)
        )
        return [
            (item, post_body(page)) for item, page in zip(items, pages, strict=True)
        ]

    async def scrape(self, region: Region) -> ScrapeResult:
        current = self.clock()
        pages = await asyncio.gather(
            *(self.client.get_page(url, NEWS_MARKER) for url in news_urls())
        )
        news = list(
            {item.url: item for page in pages for item in parse_news(page)}.values()
        )
        schedules = await self.read_posts(schedule_items(news, current))
        return schedule_from_posts(region, parse_posts(schedules, current))
