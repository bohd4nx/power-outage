from collections.abc import Callable
from datetime import datetime

from app.regions import Region
from app.scrapers import HttpProvider, ScrapeClient, ScrapeResult
from app.scrapers.oeoutagedata.constants import BASE_URL, MIRRORS, SOURCE
from app.scrapers.oeoutagedata.methods import parse_file
from app.utils.dates import now

# TODO: замінити це дзеркало власними парсерами сайтів операторів: Чернігів, Закарпаття
# і Тернопіль. Це GitHub-репозиторій однієї людини: без ліцензії, без гарантій
# доступності, а його дані не можна звірити з операторами. Перенести кожну область у
# власний пакет провайдера, потім видалити цей.


class MirrorService(HttpProvider):
    """Одне джерело дзеркала, назване ключем `MIRRORS`, читає свої файли."""

    def __init__(
        self,
        http: ScrapeClient,
        source: str = SOURCE,
        clock: Callable[[], datetime] = now,
    ) -> None:
        super().__init__(http, clock)
        self.source = source
        self.files = MIRRORS[source]
        self.regions = tuple(self.files)

    async def scrape(self, region: Region) -> ScrapeResult:
        text = await self.http.get_json(f"{BASE_URL}/{self.files[region]}")
        return ScrapeResult(schedule=parse_file(text, region, self.clock().date()))
