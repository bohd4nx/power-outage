from app.regions import Region
from app.scrapers import HttpProvider, ScrapeResult
from app.scrapers.rivneoblenergo.constants import SOURCE, TABLE_MARKER, URL
from app.scrapers.rivneoblenergo.methods import build_schedule


class RivneService(HttpProvider):
    source = SOURCE
    regions = (Region.RIVNE,)

    async def scrape(self, region: Region) -> ScrapeResult:
        page = await self.client.get_page(URL, TABLE_MARKER)
        return ScrapeResult(schedule=build_schedule(page, region, self.clock()))
