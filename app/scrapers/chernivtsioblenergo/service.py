import asyncio

from app.regions import Region
from app.scrapers import HttpProvider, ScrapeResult
from app.scrapers.chernivtsioblenergo.constants import (
    GRID_MARKER,
    NEXT_URL,
    SOURCE,
    URL,
)
from app.scrapers.chernivtsioblenergo.methods import build_schedule


class ChernivtsiService(HttpProvider):
    source = SOURCE
    regions = (Region.CHERNIVTSI,)

    async def scrape(self, region: Region) -> ScrapeResult:
        page, next_page = await asyncio.gather(
            self.client.get_page(URL, GRID_MARKER),
            self.client.get_page(NEXT_URL, GRID_MARKER),
        )
        return ScrapeResult(schedule=build_schedule(page, region, next_page))
