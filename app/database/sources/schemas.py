from datetime import date, datetime

from pydantic import BaseModel, ConfigDict

from app.regions import Region


class StoredNotice(BaseModel):
    """Оголошення, яке джерело зараз показує для області."""

    model_config = ConfigDict(frozen=True)

    source: str
    region: Region
    kinds: list[str]
    text: str
    applies_on: date | None
    first_seen_at: datetime


class StoredStatus(BaseModel):
    """Стан перевірок джерела для області, без тексту помилки."""

    model_config = ConfigDict(frozen=True)

    source: str
    region: Region
    last_checked_at: datetime
    last_success_at: datetime | None
    consecutive_failures: int
    schedule_withdrawn: bool
