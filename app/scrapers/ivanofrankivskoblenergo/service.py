import asyncio

from app.regions import Region
from app.schedules import QUEUES
from app.scrapers import HttpProvider, ScrapeResult
from app.scrapers.ivanofrankivskoblenergo.constants import (
    ARTICLES_MARKER,
    ARTICLES_URL,
    QUEUE_URL,
    SOURCE,
)
from app.scrapers.ivanofrankivskoblenergo.methods import build_schedule, extract_notice


class IvanoFrankivskService(HttpProvider):
    source = SOURCE
    regions = (Region.IVANO_FRANKIVSK,)

    async def scrape(self, region: Region) -> ScrapeResult:
        *answers, articles = await asyncio.gather(
            *(self.http.get_json(QUEUE_URL.format(queue=queue)) for queue in QUEUES),
            self.http.get_page(ARTICLES_URL, ARTICLES_MARKER),
        )
        return ScrapeResult(
            schedule=build_schedule(answers, region),
            notice=extract_notice(articles, region, self.clock().date()),
        )
