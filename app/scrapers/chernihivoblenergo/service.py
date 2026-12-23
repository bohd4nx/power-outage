from datetime import timedelta

from app.regions import Region
from app.scrapers import HttpProvider, ScrapeResult, make_schedule
from app.scrapers.chernihivoblenergo.constants import (
    IMAGE_URL,
    JPEG_SIGNATURE,
    SOURCE,
)
from app.scrapers.chernihivoblenergo.methods import read_graph


class ChernihivService(HttpProvider):
    source = SOURCE
    regions = (Region.CHERNIHIV,)

    async def scrape(self, region: Region) -> ScrapeResult:
        day, queues = read_graph(
            await self.client.get_bytes(IMAGE_URL, signature=JPEG_SIGNATURE)
        )
        current = self.clock()
        if not current.date() <= day <= current.date() + timedelta(days=1):
            return ScrapeResult(partial=True)
        # Часу публікації сайт не називає; знімок пишеться лише коли слоти змінилися,
        # тож це момент, коли графік уперше побачено.
        schedule = make_schedule(region=region, updated_at=current, days={day: queues})
        return ScrapeResult(schedule=schedule, partial=True)
