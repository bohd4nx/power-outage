import asyncio

from app.regions import Region
from app.scrapers import JSON_HEADERS, BaseClient, HttpProvider, ScrapeResult
from app.scrapers.lvivoblenergo.constants import SOURCE, TODAY_URL, TOMORROW_URL
from app.scrapers.lvivoblenergo.methods import build_schedule


class LvivClient(BaseClient):
    headers = JSON_HEADERS

    async def today(self) -> str:
        return await self.get_json(TODAY_URL)

    async def tomorrow(self) -> str:
        return await self.get_json(TOMORROW_URL)


class LvivService(HttpProvider[LvivClient]):
    client_class = LvivClient
    source = SOURCE
    regions = (Region.LVIV,)

    async def scrape(self, region: Region) -> ScrapeResult:
        today, tomorrow = await asyncio.gather(
            self.client.today(),
            self.client.tomorrow(),
        )
        return ScrapeResult(schedule=build_schedule([today, tomorrow], region))
