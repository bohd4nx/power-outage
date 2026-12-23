import asyncio

from app.regions import Region
from app.scrapers import HttpProvider, ScrapeResult
from app.scrapers.mykolaivoblenergo.constants import (
    QUEUES_URL,
    SCHEDULES_BUDGET,
    SCHEDULES_TIMEOUT,
    SCHEDULES_URL,
    SLOTS_URL,
    SOURCE,
)
from app.scrapers.mykolaivoblenergo.methods import build_schedule


class MykolaivService(HttpProvider):
    source = SOURCE
    regions = (Region.MYKOLAIV,)

    async def scrape(self, region: Region) -> ScrapeResult:
        queues, slots, schedules = await asyncio.gather(
            self.client.get_json(QUEUES_URL),
            self.client.get_json(SLOTS_URL),
            self.client.get_json(
                SCHEDULES_URL,
                attempt_timeout=SCHEDULES_TIMEOUT,
                budget=SCHEDULES_BUDGET,
            ),
        )
        return ScrapeResult(
            schedule=build_schedule(queues, slots, schedules, region, self.clock())
        )
