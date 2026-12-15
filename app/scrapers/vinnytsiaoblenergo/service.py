import asyncio

from app.notices import most_urgent
from app.regions import Region
from app.scrapers import HttpProvider, ScrapeResult, notice_from
from app.scrapers.vinnytsiaoblenergo.constants import (
    CACHE_BUSTER,
    NEWS_MARKER,
    NEWS_URL,
    NOTICE_SELECTOR,
    PAGE_MARKER,
    SOURCE,
    URL,
)
from app.scrapers.vinnytsiaoblenergo.methods import extract_news_notices


class VinnytsiaService(HttpProvider):
    """Вінниця відповідає годинами по чергах лише за адресою: банер на головній сторінці
    та новини про режим — це все, що є, тож оголошення без графіка.
    """

    source = SOURCE
    regions = (Region.VINNYTSIA,)

    async def scrape(self, region: Region) -> ScrapeResult:
        current = self.clock()
        page, news = await asyncio.gather(
            self.http.get_page(URL, PAGE_MARKER),
            self.http.get_page(
                f"{NEWS_URL}?{CACHE_BUSTER}={int(current.timestamp())}", NEWS_MARKER
            ),
        )
        banner = notice_from(page, region, NOTICE_SELECTOR, current.date())
        notices = [*extract_news_notices(news, region, current)]
        if banner:
            notices.append(banner)
        return ScrapeResult(notice=most_urgent(notices))
