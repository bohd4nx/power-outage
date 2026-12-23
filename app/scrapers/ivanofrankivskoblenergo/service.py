import asyncio

from app.regions import Region
from app.schedules import QUEUES
from app.scrapers import HttpProvider, ScrapeResult
from app.scrapers.ivanofrankivskoblenergo.constants import (
    QUEUE_URL,
    SOURCE,
)
from app.scrapers.ivanofrankivskoblenergo.methods import build_schedule


class IvanoFrankivskService(HttpProvider):
    source = SOURCE
    regions = (Region.IVANO_FRANKIVSK,)

    async def scrape(self, region: Region) -> ScrapeResult:
        answers = await asyncio.gather(
            *(self.client.get_json(QUEUE_URL.format(queue=queue)) for queue in QUEUES)
        )
        return ScrapeResult(schedule=build_schedule(answers, region))
