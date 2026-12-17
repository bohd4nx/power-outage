from pydantic import BaseModel, ConfigDict

from app.schedules import RegionSchedule


class AliasedModel(BaseModel):
    """Поле читається і за своєю назвою, і за назвою оператора."""

    model_config = ConfigDict(populate_by_name=True)


class ScrapeResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    schedule: RegionSchedule | None = None
    dated: bool = True
    """False, коли джерело не називає доби графіка (Кіровоград) і її призначає
    провайдер: графік, що слово в слово повторює попередній знімок, ще вчорашній
    (`ingest`).
    """
    partial: bool = False
    """True, коли джерело показує лише одну добу за раз (Чернігів): сусідня доба з
    попереднього знімка лишається (`ingest`).
    """
