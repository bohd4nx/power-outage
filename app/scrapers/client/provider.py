from collections.abc import Callable
from datetime import datetime

from app.scrapers.client.service import ScrapeClient
from app.utils.dates import now


class HttpProvider:
    """Час береться з `clock`, а не з `now()`, тож розбір не залежить від моменту
    запуску."""

    def __init__(self, http: ScrapeClient, clock: Callable[[], datetime] = now) -> None:
        self.http = http
        self.clock = clock
