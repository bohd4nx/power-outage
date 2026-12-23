from datetime import date

from pydantic import BaseModel, ConfigDict


class NewsItem(BaseModel):
    """Допис зі стрічки новин: `day` — дата публікації, часу сайт не показує."""

    model_config = ConfigDict(frozen=True)

    title: str
    url: str
    day: date
