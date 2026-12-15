from pydantic import BaseModel, ConfigDict, Field

from app.core import QueryFilters
from app.regions import RegionList, RegionSlug
from app.sources.enums import SourceHealth, SourceSort
from app.utils.dates import KyivDatetime


class SourceStatus(BaseModel):
    """Стан одного джерела для однієї області."""

    source: str = Field(
        description="Ідентифікатор джерела, той самий, що `source` у `/v1/schedules`.",
        examples=["dtek"],
    )
    region: RegionSlug
    status: SourceHealth = Field(
        description="`ok`: остання перевірка вдалася. `failing`: остання невдала, але "
        "успішна була не давніше за три цикли збору. `stale`: успішної не було понад "
        "три цикли збору."
    )
    last_checked_at: KyivDatetime = Field(
        description="Коли воркер востаннє звертався до джерела, успішно чи ні."
    )
    last_success_at: KyivDatetime | None = Field(
        description="Остання успішна перевірка; `null`, якщо жодної ще не було."
    )
    consecutive_failures: int = Field(
        ge=0, description="Скільки перевірок поспіль невдалі; 0 після успішної."
    )
    schedule_withdrawn: bool = Field(
        description="Джерело заявляє, що графік зараз не діє (наприклад, екстрені "
        "відключення), тому його знімок не повертається."
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "source": "dtek",
                    "region": "kyiv",
                    "status": "ok",
                    "last_checked_at": "2026-11-16T19:34:54+02:00",
                    "last_success_at": "2026-11-16T19:34:54+02:00",
                    "consecutive_failures": 0,
                    "schedule_withdrawn": False,
                }
            ]
        }
    )


class SourceFilters(QueryFilters):
    region: RegionList = Field(default_factory=list)
    sort: SourceSort = Field(
        default=SourceSort.REGION,
        description="Порядок списку: `region` (за замовчуванням), `source`, `status` "
        "(найгірші першими) або `last_success_at` (найдавніший успіх першим).",
    )
