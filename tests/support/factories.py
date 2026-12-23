from collections.abc import Mapping
from datetime import date, datetime

from app.regions import Region
from app.schedules import SLOTS_PER_DAY, RegionSchedule
from app.scrapers import CycleResult
from tests.support.constants import DAY, MOMENT

ON = "1"
OFF = "2"
UNKNOWN = "0"


def day_slots(*outages: tuple[float, float]) -> str:
    """Доба з відключеннями в годинах `[початок, кінець)`; решта — світло.

    `day_slots((2, 4), (8, 10.5))` вимикає 02:00-04:00 і 08:00-10:30.
    """
    slots = [ON] * SLOTS_PER_DAY
    for start, end in outages:
        slots[int(start * 2) : int(end * 2)] = [OFF] * (int(end * 2) - int(start * 2))
    return "".join(slots)


def make_schedule(
    region: Region = Region.KYIV,
    queues: Mapping[str, str] | None = None,
    day: date | None = None,
    updated_at: datetime = MOMENT,
    days: Mapping[date, Mapping[str, str]] | None = None,
) -> RegionSchedule:
    """Графік області: `queues` на добу `day` (за замовчуванням — справжнє сьогодні)
    або готові `days`.
    """
    queues = queues if queues is not None else {"1.1": day_slots((2, 4))}
    return RegionSchedule(
        region=region,
        updated_at=updated_at,
        days={
            when: dict(found) for when, found in (days or {day or DAY: queues}).items()
        },
    )


def cycle_counts(result: CycleResult) -> tuple[int, int, int, int]:
    """Лічильники циклу: збережено, без змін, порожньо, невдало."""
    return result.stored, result.unchanged, result.empty, result.failed
