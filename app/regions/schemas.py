from typing import Annotated, NamedTuple

from pydantic import BaseModel, Field

from app.core import QueryFilters
from app.regions.enums import Freshness, Region, RegionSort
from app.utils.dates import KyivDatetime

RegionSlug = Annotated[
    Region, Field(description="Slug області.", examples=["kyiv", "odeska-oblast"])
]

RegionList = Annotated[
    list[Region],
    Field(
        max_length=len(Region),
        description="Лише ці області; повторіть параметр, щоб вказати декілька.",
    ),
]

FreshnessStatus = Annotated[
    Freshness,
    Field(
        description="`fresh`: до джерела нещодавно вдалося достукатися. `stale`: це "
        "останній відомий графік, успішної перевірки джерела не було понад три цикли "
        "збору."
    ),
]


class RegionName(NamedTuple):
    ua: str
    en: str


class RegionInfo(BaseModel):
    """Область: назви, чи є графік і наскільки він свіжий."""

    region: RegionSlug
    name_ua: str = Field(description="Назва українською.", examples=["Одеська область"])
    name_en: str = Field(description="Назва англійською.", examples=["Odesa Oblast"])
    has_schedule: bool = Field(description="Чи є зараз графік.")
    sources: list[str] = Field(
        description="Провайдери, що мають графік для області зараз, найкращі першими; "
        "якщо їх більше одного, `/v1/schedules` повертає решту як `alternatives`.",
        examples=[["dtek", "yasno"]],
    )
    status: Freshness = Field(
        description="`fresh`: перевірено нещодавно. `stale`: графік — останній "
        "відомий, успішної перевірки джерела не було понад три цикли збору. "
        "`no_data`: графіка немає."
    )
    updated_at: KyivDatetime | None = Field(
        description="Коли джерело востаннє оновило графік."
    )
    checked_at: KyivDatetime | None = Field(
        description="Коли ми востаннє успішно перевіряли джерело."
    )


class RegionFilters(QueryFilters):
    has_schedule: bool | None = Field(
        default=None,
        description="Лише області з графіком (true) або без нього (false).",
    )
    status: Freshness | None = Field(
        default=None, description="Лише області з такою актуальністю."
    )
    sort: RegionSort = Field(
        default=RegionSort.STATUS,
        description="Порядок списку: `status` (за замовчуванням: спершу області з "
        "графіком, далі за назвою), `name`, `region` (slug) або `updated_at` "
        "(найновіше оновлені першими, області без графіка в кінці).",
    )
