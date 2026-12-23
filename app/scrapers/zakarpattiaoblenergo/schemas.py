from datetime import datetime

from pydantic import Field, TypeAdapter

from app.scrapers import AliasedModel


class Option(AliasedModel):
    value: str
    set_at: datetime = Field(alias="date")
    """Київський час із позначкою UTC, як скрізь на цій платформі."""


class OptionCollection(AliasedModel):
    members: list[Option] = Field(alias="hydra:member")


OPTIONS_ADAPTER = TypeAdapter(OptionCollection)
