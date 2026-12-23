import asyncio
from datetime import date, datetime, timedelta

from app.regions import Region
from app.schedules import RegionSchedule
from app.scrapers import BaseClient, HttpProvider, ScrapeResult, make_schedule
from app.scrapers.zakarpattiaoblenergo.constants import (
    API_URL,
    HEADERS,
    OPTIONS_URL,
    PNG_SIGNATURE,
    SOURCE,
)
from app.scrapers.zakarpattiaoblenergo.methods import parse_options, read_image


class ZakarpattiaClient(BaseClient):
    headers = HEADERS

    async def options(self) -> str:
        return await self.get_json(OPTIONS_URL)

    async def image(self, value: str) -> bytes:
        return await self.get_bytes(f"{API_URL}{value}", signature=PNG_SIGNATURE)


class ZakarpattiaService(HttpProvider[ZakarpattiaClient]):
    client_class = ZakarpattiaClient
    source = SOURCE
    regions = (Region.ZAKARPATTIA,)

    async def scrape(self, region: Region) -> ScrapeResult:
        options = parse_options(await self.client.options())
        pngs = await asyncio.gather(
            *(self.client.image(option.value) for option in options)
        )
        current = self.clock().date()
        days: dict[date, tuple[datetime, dict[str, str]]] = {}
        # Дві картинки на одну добу: чинна та, яку виклали пізніше.
        for option, png in sorted(
            zip(options, pngs, strict=True), key=lambda pair: pair[0].set_at
        ):
            day, queues = read_image(png, option.set_at)
            if current <= day <= current + timedelta(days=1):
                days[day] = (option.set_at, queues)
        return ScrapeResult(schedule=self.schedule(region, days))

    def schedule(
        self, region: Region, days: dict[date, tuple[datetime, dict[str, str]]]
    ) -> RegionSchedule | None:
        if not days:
            return None
        return make_schedule(
            region=region,
            updated_at=max(set_at for set_at, _ in days.values()),
            days={day: queues for day, (_, queues) in days.items()},
        )
