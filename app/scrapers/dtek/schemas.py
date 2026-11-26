from datetime import datetime
from typing import Any

from pydantic import BaseModel, field_validator

from app.scrapers import DATE_TIME_FORMAT
from app.scrapers.dtek.constants import HOURS
from app.scrapers.dtek.enums import HourState
from app.utils.dates import TIMEZONE


class DtekFact(BaseModel):
    """`DisconSchedule.fact` зі сторінки: unix-доба -> черга -> година -> стан."""

    data: dict[int, dict[str, dict[int, HourState]]]
    update: datetime

    @field_validator("data", mode="before")
    @classmethod
    def empty_list_means_no_days(cls, value: Any) -> Any:
        """PHP кодує порожній масив як `[]`: сайт, що не публікує графіка."""
        return {} if value == [] else value

    @field_validator("update", mode="before")
    @classmethod
    def parse_update(cls, value: Any) -> datetime:
        if not isinstance(value, str):
            raise ValueError("update must be a string")
        return datetime.strptime(value, DATE_TIME_FORMAT).replace(tzinfo=TIMEZONE)

    @field_validator("data")
    @classmethod
    def require_full_days(
        cls, value: dict[int, dict[str, dict[int, HourState]]]
    ) -> dict[int, dict[str, dict[int, HourState]]]:
        """Черга з менш ніж 24 годинами зсунула б усі слоти після прогалини."""
        for queues in value.values():
            for hours in queues.values():
                if set(hours) != set(HOURS):
                    raise ValueError("a queue must cover hours 1..24")
        return value
