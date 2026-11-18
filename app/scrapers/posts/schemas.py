from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict

from app.regions import Region


class DayPost(BaseModel):
    model_config = ConfigDict(frozen=True)

    day: date
    updated_at: datetime
    queues: dict[str, str]
    intro: str
    # Допис каже, що оновлює графік; перелічує він лише залишок доби чи всю добу, видно
    # з моменту оновлення (`remainder_slot`).
    update: bool = False
    # Старіші версії графіка цієї доби з того самого допису, найновіша перша.
    earlier: tuple[DayPost, ...] = ()


@dataclass(frozen=True)
class PostSite:
    """Оператор, що публікує графік по днях: головна сторінка посилається на дописи,
    кожен допис містить черги однієї доби.

    `find` вибирає зі сторінки `index_url` (за замовчуванням `url`) і зі сторінок
    `more_index_urls` адреси, які варто читати; адреси дописів будуються від `url`.
    `parse` читає один допис (None, коли це не графік).
    """

    source: str
    region: Region
    url: str
    index_marker: str
    post_marker: str
    find: Callable[[str, datetime], list[str]]
    parse: Callable[[str, datetime], DayPost | None]
    index_url: str | None = None
    more_index_urls: tuple[str, ...] = ()
