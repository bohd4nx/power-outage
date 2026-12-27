from datetime import date, datetime
from typing import Any

from pydantic import Field, TypeAdapter, field_validator

from app.scrapers import AliasedModel


class QueueTimes(AliasedModel):
    times: dict[str, str]


class Graph(AliasedModel):
    day: date = Field(alias="dateGraph")
    created_at: datetime = Field(alias="dateCreate")
    """Київський час із позначкою UTC."""
    queues: dict[str, QueueTimes] = Field(alias="dataJson")

    @field_validator("day", mode="before")
    @classmethod
    def date_part(cls, value: Any) -> date:
        """Доба надходить як «2026-11-23T00:00:00Z»: потрібна лише дата."""
        if not isinstance(value, str):
            raise ValueError("graph day must be a string")
        return date.fromisoformat(value[:10])


class GraphCollection(AliasedModel):
    members: list[Graph] | None = Field(alias="hydra:member")
    """Без жодного графіка API надсилає `null`, а не порожній список."""


GRAPHS_ADAPTER = TypeAdapter(GraphCollection)
