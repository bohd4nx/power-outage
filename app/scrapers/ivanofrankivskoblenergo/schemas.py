from pydantic import Field, TypeAdapter

from app.scrapers import AliasedModel


class Interval(AliasedModel):
    start: str = Field(alias="from")
    end: str = Field(alias="to")
    status: int


class DayEntry(AliasedModel):
    day: str = Field(alias="eventDate")
    approved_at: str = Field(alias="scheduleApprovedSince")
    queues: dict[str, list[Interval]]


ENTRIES_ADAPTER = TypeAdapter(list[DayEntry])
