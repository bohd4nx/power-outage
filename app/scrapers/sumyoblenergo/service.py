import asyncio
import logging
from datetime import date

from app.regions import Region
from app.schedules import RegionSchedule
from app.scrapers import HttpProvider, ScrapeResult, make_schedule
from app.scrapers.sumyoblenergo.constants import (
    BASE_URL,
    NEWS_MARKER,
    NEWS_URLS,
    PNG_SIGNATURE,
    SOURCE,
)
from app.scrapers.sumyoblenergo.methods import (
    image_path,
    latest_posts,
    parse_news,
    read_table,
)
from app.scrapers.sumyoblenergo.schemas import Post
from app.utils.dates import TIMEZONE

logger = logging.getLogger(__name__)


class SumyService(HttpProvider):
    source = SOURCE
    regions = (Region.SUMY,)

    async def scrape(self, region: Region) -> ScrapeResult:
        pages = await asyncio.gather(
            *(self.client.get_page(url, NEWS_MARKER) for url in NEWS_URLS)
        )
        posts = latest_posts(
            (post for page in pages for post in parse_news(page)), self.clock().date()
        )
        tables: dict[date, tuple[Post, str]] = {}
        for day, post in posts.items():
            path = image_path(post)
            if path is None:
                # Новіший допис без таблиці міг скасувати графік: стару не беремо.
                logger.warning("%s: the latest post for %s has no table", SOURCE, day)
                continue
            tables[day] = (post, path)
        return ScrapeResult(schedule=await self.schedule(region, tables))

    async def schedule(
        self, region: Region, tables: dict[date, tuple[Post, str]]
    ) -> RegionSchedule | None:
        """Завантажує картинки й читає таблиці; без картинок графіка немає."""
        if not tables:
            return None
        pngs = await asyncio.gather(
            *(
                self.client.get_bytes(f"{BASE_URL}{path}", signature=PNG_SIGNATURE)
                for _, path in tables.values()
            )
        )
        return make_schedule(
            region=region,
            updated_at=max(post.updated_at for post, _ in tables.values()).astimezone(
                TIMEZONE
            ),
            days={day: read_table(png) for day, png in zip(tables, pngs, strict=True)},
        )
