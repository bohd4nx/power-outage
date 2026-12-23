import json
from datetime import date, datetime

from app.regions import Region
from app.schedules import RegionSchedule, slots_string
from app.scrapers import ParseError, make_schedule
from app.scrapers.dtek.constants import (
    FACT_MARKER,
    HOUR_SLOTS,
    HOURS,
)
from app.scrapers.dtek.enums import HourState
from app.scrapers.dtek.schemas import DtekFact
from app.utils.dates import TIMEZONE


def extract_fact(html: str) -> DtekFact:
    """Об'єкт графіка зі сторінки; `ParseError`, якщо його немає або форма інша."""
    start = html.find(FACT_MARKER)
    if start == -1:
        raise ParseError("schedule data not found in the page")

    try:
        payload, _ = json.JSONDecoder().raw_decode(html, start + len(FACT_MARKER))
        return DtekFact.model_validate(payload)
    except ValueError as error:
        raise ParseError(f"unexpected schedule format: {error}") from error


def hours_to_slots(hours: dict[int, HourState]) -> str:
    """Година `h` охоплює від `h-1:00` до `h:00`, тож кожна година стає двома
    30-хвилинними слотами.
    """
    return slots_string(state for hour in HOURS for state in HOUR_SLOTS[hours[hour]])


def day_of(timestamp: int) -> date:
    """Ключ доби — unix-час її київської опівночі."""
    try:
        return datetime.fromtimestamp(timestamp, TIMEZONE).date()
    except (ValueError, OverflowError, OSError) as error:
        raise ParseError(f"unreadable day {timestamp}: {error}") from error


def build_schedule(fact: DtekFact, region: Region) -> RegionSchedule:
    """Черги називаються `GPV<queue>`."""
    days = {
        day_of(timestamp): {
            queue.removeprefix("GPV"): hours_to_slots(hours)
            for queue, hours in queues.items()
        }
        for timestamp, queues in fact.data.items()
    }
    return make_schedule(region=region, updated_at=fact.update, days=days)
