import json
from datetime import date
from typing import Annotated, Self

from pydantic import (
    BaseModel,
    Field,
    StringConstraints,
    model_validator,
)

from app.core import QueryFilters
from app.regions import FreshnessStatus, Region, RegionList, RegionSlug
from app.schedules.constants import MAX_QUEUES, QUEUE_PATTERN, SLOTS_PATTERN
from app.schedules.enums import Day, Power
from app.utils.dates import KyivDatetime
from app.utils.text import sha256_hex

QueueName = Annotated[str, StringConstraints(pattern=QUEUE_PATTERN)]
SourceName = Annotated[str, Field(examples=["dtek"])]

DaySlots = Annotated[
    str,
    StringConstraints(pattern=SLOTS_PATTERN),
    Field(
        description=(
            "48 символів, по одному на 30-хвилинний проміжок від 00:00: "
            "0 = невідомо, 1 = є світло, 2 = немає світла."
        ),
        examples=["111111111111111111122222222111111111111122222222"],
    ),
]


UpdatedAt = Annotated[
    KyivDatetime,
    Field(
        description="Коли джерело востаннє оновило цей графік; якщо воно не публікує "
        "часу оновлення, — коли ми його зчитали."
    ),
]
DayQueues = Annotated[
    dict[date, dict[QueueName, DaySlots]],
    Field(
        min_length=1,
        description="Дата (Київ) -> черга -> 48 проміжків цієї доби.",
        examples=[{"2026-11-16": {"1.1": "1" * 48}}],
    ),
]


class RegionSchedule(BaseModel):
    """Графік черг області: доба -> черга -> проміжки."""

    region: RegionSlug
    updated_at: UpdatedAt
    days: DayQueues

    def fingerprint(self) -> str:
        """Хеш лише слотів: сама зміна `updated_at` не вважається зміною."""
        days = {day.isoformat(): queues for day, queues in self.days.items()}
        return sha256_hex(json.dumps(days, sort_keys=True))


class SourceSchedule(BaseModel):
    """Графік області так, як його публікує один провайдер."""

    source: SourceName = Field(
        description="Провайдер, від якого походить графік, наприклад "
        "`dtek`, `yasno`, `yasno-dnem`, `yasno-cek` або `lvivoblenergo`."
    )
    updated_at: UpdatedAt
    days: DayQueues
    status: FreshnessStatus


class RegionScheduleResponse(RegionSchedule):
    """Графік області у відповіді: від найкращого провайдера, інші — як варіанти."""

    source: SourceName = Field(
        description="Основний провайдер: з нього береться графік, коли застосунок не "
        "має власних вподобань. Свіжий провайдер стоїть вище за застарілий, далі за "
        "пріоритетом."
    )
    status: FreshnessStatus
    alternatives: list[SourceSchedule] = Field(
        default_factory=list,
        description="Та сама область від інших її провайдерів, найкращі першими; "
        "порожньо, якщо область покриває лише один провайдер. Черги та проміжки в "
        "провайдерів можуть трохи відрізнятися, тому застосунок обирає одного, а не "
        "змішує їх.",
    )


class ScheduleFilters(QueryFilters):
    region: RegionList = Field(default_factory=list)
    queue: list[QueueName] = Field(
        default_factory=list,
        max_length=MAX_QUEUES,
        description="Лише ці черги вибраних областей; повторіть параметр, щоб вказати "
        "декілька. Потребує `region`.",
        examples=[["1.1", "2.2"]],
    )

    date: Day | None = Field(
        default=None,
        description="Лише ця доба; пропустіть, щоб отримати сьогодні й завтра разом. "
        "Ще не опублікована доба повертається самими нулями (невідомо).",
    )

    @model_validator(mode="after")
    def queue_requires_region(self) -> Self:
        if self.queue and not self.region:
            raise ValueError("`queue` requires `region`")
        return self


class RegionFilter(QueryFilters):
    region: Region = Field(description="Slug області.", examples=["kyiv"])


class QueueFilters(RegionFilter):
    queue: QueueName = Field(description="Черга, про яку питаєте.", examples=["1.1"])


class RegionQueues(BaseModel):
    """Черги, за якими область має графік."""

    region: RegionSlug
    source: SourceName = Field(description="Провайдер, з графіка якого взято черги.")
    queues: list[str] = Field(
        description="Імена черг оператора, від меншої до більшої.",
        examples=[["1.1", "1.2", "2.1"]],
    )


class QueueOutlook(BaseModel):
    """Чи є світло в черзі зараз і коли воно зміниться."""

    region: RegionSlug
    queue: str = Field(description="Черга, про яку відповідь.", examples=["1.1"])
    source: SourceName = Field(description="Провайдер, з графіка якого це обчислено.")
    status: FreshnessStatus
    at: KyivDatetime = Field(description="Момент, для якого обчислено відповідь.")
    power: Power = Field(
        description="`on`: світло є; `off`: світла немає; `unknown`: графік цього "
        "слота невідомий (наприклад, завтра ще не опубліковано)."
    )
    changes_at: KyivDatetime | None = Field(
        description="Початок найближчого слота з відомим іншим станом, ніж зараз "
        "(для `unknown` — найближчого відомого слота). `null`, якщо в опублікованих "
        "добах такого немає."
    )
    next_outage_start: KyivDatetime | None = Field(
        description="Початок найближчого відключення, що починається після поточного "
        "слота; `null`, якщо в опублікованих добах його немає."
    )
    next_outage_end: KyivDatetime | None = Field(
        description="Кінець цього відключення: початок наступного слота без "
        "відключення (також невідомого) або кінець опублікованих діб, якщо "
        "відключення триває до їх завершення. `null`, якщо відключення немає."
    )
