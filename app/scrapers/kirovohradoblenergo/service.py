import asyncio

from app.notices import Notice
from app.regions import Region
from app.scrapers import HttpProvider, ScrapeResult, notice_from
from app.scrapers.kirovohradoblenergo.constants import (
    AJAX_HEADERS,
    GRAPHS_URL,
    PAGE_MARKER,
    PAGE_URL,
    SOURCE,
    WARNING_MARKER,
    WARNING_SELECTOR,
    WARNINGS_MARKER,
    WARNINGS_URL,
)
from app.scrapers.kirovohradoblenergo.methods import (
    build_schedule,
    extract_token,
    find_post,
)


class KirovohradService(HttpProvider):
    source = SOURCE
    regions = (Region.KIROVOHRAD,)

    async def scrape(self, region: Region) -> ScrapeResult:
        graphs, notice = await asyncio.gather(self.graphs(), self.notice(region))
        return ScrapeResult(
            schedule=build_schedule(graphs, region, self.clock()),
            notice=notice,
            dated=False,
        )

    async def graphs(self) -> str:
        # Токен і cookie видає сторінка, без них ендпоінт графіків відмовляє.
        page = await self.http.get_page(PAGE_URL, PAGE_MARKER)
        return await self.http.post_json(
            GRAPHS_URL, {"ajax": 1, "token": extract_token(page)}, AJAX_HEADERS
        )

    async def notice(self, region: Region) -> Notice | None:
        current = self.clock()
        index = await self.http.get_page(WARNINGS_URL, WARNINGS_MARKER)
        address = find_post(index, current.date())
        if address is None:
            return None
        post = await self.http.get_page(address, WARNING_MARKER)
        return notice_from(post, region, WARNING_SELECTOR, current.date())
