import asyncio

from app.regions import Region
from app.scrapers import JSON_HEADERS, HttpProvider, ScrapeResult
from app.scrapers.volynoblenergo.constants import (
    API_URL,
    GRAPHS_URL,
    PNG_SIGNATURE,
    SOURCE,
)
from app.scrapers.volynoblenergo.methods import build_schedule, latest_graphs


class VolynService(HttpProvider):
    source = SOURCE
    regions = (Region.VOLYN,)

    async def scrape(self, region: Region) -> ScrapeResult:
        graphs = latest_graphs(
            await self.http.get_json(GRAPHS_URL, headers=JSON_HEADERS),
            self.clock().date(),
        )
        pngs = await asyncio.gather(
            *(
                self.http.get_bytes(
                    f"{API_URL}{graph.image.url}", signature=PNG_SIGNATURE
                )
                for graph in graphs.values()
            )
        )
        images = {
            day: (png, graph)
            for (day, graph), png in zip(graphs.items(), pngs, strict=True)
        }
        return ScrapeResult(schedule=build_schedule(images, region))
