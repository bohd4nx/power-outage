from pydantic import BaseModel, ConfigDict

from app.notices import Notice
from app.schedules import RegionSchedule


class AliasedModel(BaseModel):
    """Поле читається і за своєю назвою, і за назвою оператора."""

    model_config = ConfigDict(populate_by_name=True)


class ScrapeResult(BaseModel):
    """Що дав один візит до джерела; кожна частина може бути відсутня."""

    model_config = ConfigDict(frozen=True)

    schedule: RegionSchedule | None = None
    notice: Notice | None = None
    dated: bool = True
    """False, коли джерело не називає доби графіка (Кіровоград) і її призначає
    провайдер: графік, що слово в слово повторює попередній знімок, ще вчорашній
    (`ingest`).
    """
    withdrawn: bool = False
    """Джерело прямо заявляє, що жодний графік зараз не діє: збережений знімок
    перестає віддаватися, доки джерело не опублікує графік знову.
    """
