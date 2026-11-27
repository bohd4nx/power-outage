from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field, TypeAdapter, field_validator

from app.scrapers import AliasedModel
from app.scrapers.yasno.enums import SlotType
from app.utils.dates import kyiv_date


class Slot(BaseModel):
    """Проміжок доби в хвилинах від опівночі."""

    start: int
    end: int
    type: SlotType


class Day(AliasedModel):
    slots: list[Slot]
    on: date = Field(alias="date")
    status: str

    @field_validator("on", mode="before")
    @classmethod
    def midnight_to_date(cls, value: Any) -> date:
        """Дата надходить як київська опівніч зі своїм зсувом."""
        if not isinstance(value, str):
            raise ValueError("day date must be a string")
        return kyiv_date(datetime.fromisoformat(value))


class Group(AliasedModel):
    today: Day
    tomorrow: Day
    updated_on: datetime = Field(alias="updatedOn")


GROUPS_ADAPTER = TypeAdapter(dict[str, Group])
