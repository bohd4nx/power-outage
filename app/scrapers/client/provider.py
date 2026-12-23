from collections.abc import Callable
from datetime import datetime
from typing import ClassVar, cast

from app.scrapers.client.base import BaseClient
from app.scrapers.client.service import ScrapeClient
from app.utils.dates import now


class HttpProvider[C: BaseClient = BaseClient]:
    """Час береться з `clock`, а не з `now()`, тож розбір не залежить від моменту
    запуску. Запити йдуть через `client_class` оператора з його власними заголовками.
    """

    client_class: ClassVar[type[BaseClient]] = BaseClient

    def __init__(self, http: ScrapeClient, clock: Callable[[], datetime] = now) -> None:
        self.client = cast(C, self.client_class(http))
        self.clock = clock
