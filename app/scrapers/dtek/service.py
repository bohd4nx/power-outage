from app.regions import Region
from app.scrapers import HttpProvider, ScrapeResult
from app.scrapers.dtek.constants import FACT_MARKER, SOURCE, URLS
from app.scrapers.dtek.methods import build_schedule, extract_fact


class DtekService(HttpProvider):
    source = SOURCE
    regions = tuple(URLS)

    async def scrape(self, region: Region) -> ScrapeResult:
        html = await self.client.get_page(URLS[region], FACT_MARKER)
        fact = extract_fact(html)
        return ScrapeResult(
            schedule=build_schedule(fact, region) if fact.data else None
        )
