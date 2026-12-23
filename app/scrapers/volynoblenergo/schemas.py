from datetime import date, datetime
from typing import Any

from pydantic import Field, TypeAdapter, field_validator

from app.scrapers import AliasedModel


class GraphImage(AliasedModel):
    url: str = Field(alias="contentUrl")
    uploaded_at: datetime = Field(alias="uploadTimestamp")


class Graph(AliasedModel):
    day: date = Field(alias="dateGraph")
    image: GraphImage = Field(alias="imageUrl")

    @field_validator("day", mode="before")
    @classmethod
    def date_part(cls, value: Any) -> date:
        """Доба надходить як «2026-11-23T00:00:00+00:00»: потрібна лише дата."""
        if not isinstance(value, str):
            raise ValueError("graph day must be a string")
        return date.fromisoformat(value[:10])


GRAPHS_ADAPTER = TypeAdapter(list[Graph])
