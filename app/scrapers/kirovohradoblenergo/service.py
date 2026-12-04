from app.regions import Region
from app.scrapers import HttpProvider, ScrapeResult
from app.scrapers.kirovohradoblenergo.constants import (
    AJAX_HEADERS,
    GRAPHS_URL,
    PAGE_MARKER,
    PAGE_URL,
    SOURCE,
)
from app.scrapers.kirovohradoblenergo.methods import build_schedule, extract_token


class KirovohradService(HttpProvider):
    source = SOURCE
    regions = (Region.KIROVOHRAD,)

    async def scrape(self, region: Region) -> ScrapeResult:
        # Токен і cookie видає сторінка, без них ендпоінт графіків відмовляє.
        page = await self.http.get_page(PAGE_URL, PAGE_MARKER)
        graphs = await self.http.post_json(
            GRAPHS_URL, {"ajax": 1, "token": extract_token(page)}, AJAX_HEADERS
        )
        return ScrapeResult(
            schedule=build_schedule(graphs, region, self.clock()), dated=False
        )
