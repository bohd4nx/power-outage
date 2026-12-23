from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.regions import Region


class StoredStatus(BaseModel):
    """Стан перевірок джерела для області, без тексту помилки."""

    model_config = ConfigDict(frozen=True)

    source: str
    region: Region
    last_checked_at: datetime
    last_success_at: datetime | None
    consecutive_failures: int
