from pydantic import Field, TypeAdapter

from app.scrapers import AliasedModel


class Option(AliasedModel):
    value: str


class OptionCollection(AliasedModel):
    members: list[Option] = Field(alias="hydra:member")


OPTION_ADAPTER = TypeAdapter(OptionCollection)
