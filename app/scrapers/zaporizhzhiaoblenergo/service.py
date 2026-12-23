from app.regions import Region
from app.scrapers import HttpProvider, ScrapeResult
from app.scrapers.zaporizhzhiaoblenergo.constants import PAGE_MARKER, SOURCE, URL
from app.scrapers.zaporizhzhiaoblenergo.methods import build_result


class ZaporizhzhiaService(HttpProvider):
    source = SOURCE
    regions = (Region.ZAPORIZHZHIA,)

    async def scrape(self, region: Region) -> ScrapeResult:
        page = await self.client.get_page(URL, PAGE_MARKER)
        return build_result(page, region, self.clock())
