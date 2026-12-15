from app.regions import Region
from app.scrapers import HttpProvider, ScrapeResult
from app.scrapers.zhytomyroblenergo.constants import PAGE_MARKER, SOURCE, URL
from app.scrapers.zhytomyroblenergo.methods import build_schedule, extract_notice


class ZhytomyrService(HttpProvider):
    source = SOURCE
    regions = (Region.ZHYTOMYR,)

    async def scrape(self, region: Region) -> ScrapeResult:
        page = await self.http.get_page(URL, PAGE_MARKER)
        return ScrapeResult(
            schedule=build_schedule(page, region),
            notice=extract_notice(page, region, self.clock().date()),
        )
