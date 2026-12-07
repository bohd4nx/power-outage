from datetime import datetime, time

from pydantic import BaseModel, Field, TypeAdapter

from app.scrapers import AliasedModel
from app.scrapers.mykolaivoblenergo.enums import SlotType


class QueueItem(BaseModel):
    id: int
    name: str


class TimeSlotItem(BaseModel):
    id: int
    start: time


class SeriesItem(BaseModel):
    """Один запис відключення: ця черга має `type` протягом цього слота."""

    time_series_id: int
    outage_queue_id: int
    type: SlotType
    updated_at: datetime


class ScheduleItem(AliasedModel):
    """Відключення однієї доби, від її локальної опівночі до моменту перед наступною."""

    start: datetime = Field(alias="from")
    series: list[SeriesItem]


QUEUES_ADAPTER = TypeAdapter(list[QueueItem])
SLOTS_ADAPTER = TypeAdapter(list[TimeSlotItem])
SCHEDULES_ADAPTER = TypeAdapter(list[ScheduleItem])
