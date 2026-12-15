from app.regions import Region
from app.scrapers import HttpProvider, ScrapeResult, notice_from
from app.scrapers.dtek.constants import (
    FACT_MARKER,
    NOTICE_SELECTOR,
    PARTIAL_AREA,
    SCHEDULES_VOID,
    SOURCE,
    URLS,
)
from app.scrapers.dtek.methods import build_schedule, extract_fact


class DtekService(HttpProvider):
    source = SOURCE
    regions = tuple(URLS)

    async def scrape(self, region: Region) -> ScrapeResult:
        html = await self.http.get_page(URLS[region], FACT_MARKER)
        fact = extract_fact(html)
        notice = notice_from(html, region, NOTICE_SELECTOR, self.clock().date())
        schedules_apply = not (
            notice
            and SCHEDULES_VOID.search(notice.text)
            and not PARTIAL_AREA.search(notice.text)
        )
        return ScrapeResult(
            schedule=build_schedule(fact, region)
            if fact.data and schedules_apply
            else None,
            notice=notice,
            withdrawn=not schedules_apply,
        )
