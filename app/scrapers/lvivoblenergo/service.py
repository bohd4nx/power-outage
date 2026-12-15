import asyncio

from app.regions import Region
from app.scrapers import JSON_HEADERS, HttpProvider, ScrapeResult
from app.scrapers.lvivoblenergo.constants import (
    NEWS_URL,
    SOURCE,
    TODAY_URL,
    TOMORROW_URL,
)
from app.scrapers.lvivoblenergo.methods import build_schedule, extract_notice


class LvivService(HttpProvider):
    source = SOURCE
    regions = (Region.LVIV,)

    async def scrape(self, region: Region) -> ScrapeResult:
        today, tomorrow, news = await asyncio.gather(
            self.http.get_json(TODAY_URL, headers=JSON_HEADERS),
            self.http.get_json(TOMORROW_URL, headers=JSON_HEADERS),
            self.http.get_json(NEWS_URL, headers=JSON_HEADERS),
        )
        return ScrapeResult(
            schedule=build_schedule([today, tomorrow], region),
            notice=extract_notice(news, region, self.clock().date()),
        )
