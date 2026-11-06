from pydantic import BaseModel, ConfigDict, field_validator


class QueryFilters(BaseModel):
    """Параметри запиту ендпоінта: усе невідоме відхиляється, а повторене значення в
    списку враховується один раз.
    """

    model_config = ConfigDict(extra="forbid")

    @field_validator("*")
    @classmethod
    def drop_duplicates(cls, value: object) -> object:
        return list(dict.fromkeys(value)) if isinstance(value, list) else value
