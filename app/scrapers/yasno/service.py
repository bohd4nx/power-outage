from collections.abc import Callable
from datetime import datetime

from app.regions import Region
from app.scrapers import HttpProvider, ScrapeClient, ScrapeResult, parse_json
from app.scrapers.yasno.constants import BASE_URL, OPERATORS
from app.scrapers.yasno.methods import build_schedule, extract_notice, is_withdrawn
from app.scrapers.yasno.schemas import GROUPS_ADAPTER
from app.utils.dates import now


class YasnoService(HttpProvider):
    """Один оператор Yasno, названий ключем `OPERATORS`, є одним джерелом."""

    def __init__(
        self,
        http: ScrapeClient,
        source: str,
        clock: Callable[[], datetime] = now,
    ) -> None:
        super().__init__(http, clock)
        self.source = source
        self.endpoints = OPERATORS[source]
        self.regions = tuple(self.endpoints)

    async def scrape(self, region: Region) -> ScrapeResult:
        url = f"{BASE_URL}/{self.endpoints[region]}/planned-outages"
        groups = parse_json(GROUPS_ADAPTER, await self.http.get_json(url), "Yasno")
        return ScrapeResult(
            schedule=build_schedule(groups, region),
            notice=extract_notice(groups, region, self.clock().date()),
            withdrawn=is_withdrawn(groups),
        )
