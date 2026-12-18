from app.regions import Region
from app.scrapers import BaseClient, HttpProvider, ScrapeResult
from app.scrapers.kirovohradoblenergo.constants import (
    AJAX_HEADERS,
    GRAPHS_URL,
    PAGE_MARKER,
    PAGE_URL,
    SOURCE,
)
from app.scrapers.kirovohradoblenergo.methods import build_schedule, extract_token


class KirovohradClient(BaseClient):
    headers = AJAX_HEADERS

    async def page(self) -> str:
        return await self.get_page(PAGE_URL, PAGE_MARKER)

    async def graphs(self, token: str) -> str:
        return await self.post_json(GRAPHS_URL, {"ajax": 1, "token": token})


class KirovohradService(HttpProvider[KirovohradClient]):
    client_class = KirovohradClient
    source = SOURCE
    regions = (Region.KIROVOHRAD,)

    async def scrape(self, region: Region) -> ScrapeResult:
        # Токен і cookie видає сторінка, без них ендпоінт графіків відмовляє.
        page = await self.client.page()
        graphs = await self.client.graphs(extract_token(page))
        return ScrapeResult(
            schedule=build_schedule(graphs, region, self.clock()), dated=False
        )
