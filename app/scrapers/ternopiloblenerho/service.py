import asyncio
import logging
from datetime import date

from app.regions import Region
from app.scrapers import BaseClient, HttpProvider, ScrapeResult
from app.scrapers.ternopiloblenerho.constants import ADDRESSES, HEADERS, SOURCE
from app.scrapers.ternopiloblenerho.methods import (
    build_schedule,
    key_header,
    parse_graphs,
    query_url,
)
from app.scrapers.ternopiloblenerho.schemas import Graph

logger = logging.getLogger(__name__)


class TernopilClient(BaseClient):
    headers = HEADERS

    async def graphs(self, queue: str, address: str, current: date) -> str:
        return await self.get_json(
            query_url(queue, address, current), headers=key_header(address)
        )


class TernopilService(HttpProvider[TernopilClient]):
    client_class = TernopilClient
    source = SOURCE
    regions = (Region.TERNOPIL,)

    async def scrape(self, region: Region) -> ScrapeResult:
        answers = await asyncio.gather(
            *(self.graphs(queue, address) for queue, address in ADDRESSES.items())
        )
        graphs = [graph for answer in answers for graph in answer]
        return ScrapeResult(
            schedule=build_schedule(graphs, region, self.clock().date())
        )

    async def graphs(self, queue: str, address: str) -> list[Graph]:
        current = self.clock().date()
        graphs = parse_graphs(await self.client.graphs(queue, address, current))
        if any(queue not in graph.queues for graph in graphs):
            # Будинок перевели в іншу чергу: потрібна нова адреса-представник.
            logger.warning(
                "%s: address %s no longer answers for queue %s", SOURCE, address, queue
            )
        return graphs
