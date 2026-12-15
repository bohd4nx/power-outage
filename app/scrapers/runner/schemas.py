from collections.abc import Sequence
from datetime import date
from typing import Protocol

from pydantic import BaseModel, ConfigDict

from app.regions import Region
from app.scrapers.runner.enums import Outcome
from app.scrapers.schemas import ScrapeResult


class RegionReport(BaseModel):
    """Підсумок одного візиту до джерела; `published` — доби, для яких оператор показав
    справжні години, а не лише нулі.
    """

    model_config = ConfigDict(frozen=True)

    source: str
    region: Region
    outcome: Outcome
    published: frozenset[date] = frozenset()


class CycleResult(BaseModel):
    """Підсумок циклу. Лічильники рахують перевірки пар (джерело, область), а область
    із кількома джерелами в `reports` трапляється кілька разів, тому підсумки за
    областями беруться з методів нижче.
    """

    model_config = ConfigDict(frozen=True)

    stored: int = 0
    unchanged: int = 0
    empty: int = 0
    failed: int = 0
    reports: tuple[RegionReport, ...] = ()

    @property
    def scraped(self) -> frozenset[Region]:
        """Області, які хоча б одне джерело перевірило без помилки."""
        return frozenset(
            report.region
            for report in self.reports
            if report.outcome is not Outcome.FAILED
        )

    @property
    def failing(self) -> frozenset[Region]:
        """Області, де хоча б одна перевірка закінчилася помилкою."""
        return frozenset(
            report.region for report in self.reports if report.outcome is Outcome.FAILED
        )

    def published_on(self, day: date) -> frozenset[Region]:
        """Області, для яких цього циклу знайшлися години на `day`."""
        return frozenset(
            report.region for report in self.reports if day in report.published
        )


class Provider(Protocol):
    @property
    def source(self) -> str: ...

    @property
    def regions(self) -> Sequence[Region]: ...

    async def scrape(self, region: Region) -> ScrapeResult:
        """Один візит до джерела. Порожній результат означає, що воно нічого не
        опублікувало.
        """
        ...


class Sink(Protocol):
    """Куди потрапляє знайдене циклом."""

    async def store(
        self, source: str, region: Region, result: ScrapeResult
    ) -> bool | None:
        """Зберігає результат візиту разом з успішною перевіркою джерела: графік (його
        відсутній результат нічого не стирає), оголошення (відсутнє очищає збережене).
        Повертає, чи графік відрізнявся від збереженого, None, якщо джерело не
        публікує графіка.
        """
        ...

    async def fail(self, source: str, region: Region, error: str) -> None:
        """Фіксує невдалу перевірку."""
        ...

    async def prune(self) -> int:
        """Видаляє знімки, що вийшли за ліміт історії; повертає, скільки видалено."""
        ...
