import asyncio

from app.regions import Region
from app.scrapers import JSON_HEADERS, BaseClient, HttpProvider, ScrapeResult
from app.scrapers.volynoblenergo.constants import (
    API_URL,
    GRAPHS_URL,
    PNG_SIGNATURE,
    SOURCE,
)
from app.scrapers.volynoblenergo.methods import build_schedule, latest_graphs


class VolynClient(BaseClient):
    headers = JSON_HEADERS

    async def graphs(self) -> str:
        return await self.get_json(GRAPHS_URL)

    async def image(self, path: str) -> bytes:
        return await self.get_bytes(f"{API_URL}{path}", signature=PNG_SIGNATURE)


class VolynService(HttpProvider[VolynClient]):
    client_class = VolynClient
    source = SOURCE
    regions = (Region.VOLYN,)

    async def scrape(self, region: Region) -> ScrapeResult:
        graphs = latest_graphs(
            await self.client.graphs(),
            self.clock().date(),
        )
        pngs = await asyncio.gather(
            *(self.client.image(graph.image.url) for graph in graphs.values())
        )
        images = {
            day: (png, graph)
            for (day, graph), png in zip(graphs.items(), pngs, strict=True)
        }
        return ScrapeResult(schedule=build_schedule(images, region))
