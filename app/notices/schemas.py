from datetime import date

from pydantic import BaseModel, ConfigDict, Field

from app.core import QueryFilters
from app.notices.constants import MAX_TEXT_LENGTH
from app.notices.enums import NoticeKind, NoticeSort
from app.regions import RegionList, RegionSlug
from app.utils.dates import KyivDatetime
from app.utils.text import sha256_hex


class NoticeBase(BaseModel):
    """Те, що каже оголошення оператора, незалежно від джерела."""

    region: RegionSlug
    kinds: list[NoticeKind] = Field(
        min_length=1,
        description="Про що оголошення; одне оголошення може охоплювати "
        "декілька видів, наприклад екстрені відключення в одних районах "
        "і стабілізаційні в решті.",
        examples=[["emergency", "scheduled"]],
    )
    text: str = Field(
        min_length=1,
        max_length=MAX_TEXT_LENGTH,
        description="Формулювання оголошення українською: оригінальне оператора або, "
        "якщо джерело не має власного тексту (Yasno), сформоване нами. Обрізається до "
        f"{MAX_TEXT_LENGTH} символів.",
    )

    def fingerprint(self) -> str:
        """Хеш того, що каже оголошення, щоб відрізнити нове від того самого."""
        kinds = ",".join(sorted(kind.value for kind in self.kinds))
        return sha256_hex(f"{kinds}|{self.text}")


class Notice(NoticeBase):
    """Оголошення, яке знайшов провайдер. `applies_on` лише для внутрішнього обліку: з
    відповіді API його прибрано.
    """

    applies_on: date | None = None
    """Доба з тексту оголошення («16.11», «сьогодні», «завтра»), інакше None."""


class NoticeResponse(NoticeBase):
    """Оголошення у відповіді."""

    since: KyivDatetime = Field(
        description="Коли ми вперше побачили це формулювання; скидається, якщо "
        "текст зміниться."
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "region": "dnipropetrovska-oblast",
                    "kinds": ["emergency", "scheduled"],
                    "text": "За розпорядженням НЕК Укренерго в м. Дніпро та "
                    "Дніпровський район діють екстрені відключення. "
                    "Для решти області стабілізаційні відключення.",
                    "since": "2026-11-16T02:34:52+02:00",
                },
                {
                    "region": "kyiv",
                    "kinds": ["scheduled"],
                    "text": "За наказом НЕК Укренерго 16.11 діють стабілізаційні "
                    "відключення електроенергії.",
                    "since": "2026-11-16T02:34:52+02:00",
                },
            ]
        }
    )


class NoticeFilters(QueryFilters):
    region: RegionList = Field(default_factory=list)
    kind: list[NoticeKind] = Field(
        default_factory=list,
        max_length=len(NoticeKind),
        description="Лише оголошення, що охоплюють хоча б один із цих видів.",
    )
    sort: NoticeSort = Field(
        default=NoticeSort.SEVERITY,
        description="Порядок списку: `severity` (за замовчуванням: найтерміновіші "
        "першими), `region` (за slug) або `since` (найновіші першими).",
    )
