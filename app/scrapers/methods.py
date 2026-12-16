from collections.abc import Collection, Iterable, Mapping
from datetime import date, datetime

from pydantic import TypeAdapter, ValidationError

from app.regions import Region
from app.schedules import (
    ON_DAY,
    QUEUES,
    SLOT_MINUTES,
    SLOTS_PER_DAY,
    PowerState,
    RegionSchedule,
    slots_from_ranges,
)
from app.scrapers.constants import (
    INTERVAL_PATTERN,
    QUEUE_INTERVALS_PATTERN,
)
from app.scrapers.exceptions import ParseError
from app.utils.dates import TIMEZONE, time_of_day_stamp


def parse_json[T](adapter: TypeAdapter[T], text: str, what: str) -> T:
    """Документ як тип адаптера; інша форма — це `ParseError`."""
    try:
        return adapter.validate_json(text)
    except ValidationError as error:
        raise ParseError(f"unexpected {what} format: {error}") from error


def make_schedule(
    region: Region,
    updated_at: datetime,
    days: dict[date, dict[str, str]],
) -> RegionSchedule:
    """Порушення правил графіка (назва черги, рядок слотів) — це `ParseError`."""
    try:
        return RegionSchedule(region=region, updated_at=updated_at, days=days)
    except ValueError as error:
        raise ParseError(f"invalid schedule: {error}") from error


def ranges_to_slots(ranges: Iterable[tuple[int, int, PowerState]]) -> str:
    """`slots_from_ranges`, де некоректний проміжок — це `ParseError`."""
    try:
        return slots_from_ranges(ranges)
    except ValueError as error:
        raise ParseError(str(error)) from error


def intervals_to_slots(text: str) -> str:
    """Проміжки відключень з тексту в 48 слотів."""
    ranges = []
    for start_h, start_m, end_h, end_m in INTERVAL_PATTERN.findall(text):
        start = int(start_h) * 60 + int(start_m)
        end = int(end_h) * 60 + int(end_m)
        # Деякі оператори пишуть кінець доби як 00:00 чи 23:59 замість 24:00.
        if (end == 0 and start > 0) or end == SLOTS_PER_DAY * SLOT_MINUTES - 1:
            end = SLOTS_PER_DAY * SLOT_MINUTES
        ranges.append((start, end, PowerState.OFF))
    return ranges_to_slots(ranges)


def outages_to_slots(outages: Collection[tuple[str, str]]) -> str:
    """Пара не за форматом «HH:MM» — `ParseError`, а не мовчки пропущене відключення."""
    text = ", ".join(f"{start}-{end}" for start, end in outages)
    if len(INTERVAL_PATTERN.findall(text)) != len(outages):
        raise ParseError(f"unreadable outage intervals {list(outages)!r}")
    return intervals_to_slots(text)


def queue_slots(text: str) -> dict[str, str]:
    """Черга -> слоти за проміжками після неї; черга, названа двічі, лишає перший."""
    queues: dict[str, str] = {}
    for match in QUEUE_INTERVALS_PATTERN.finditer(text):
        queues.setdefault(match.group(1), intervals_to_slots(match.group(2)))
    return queues


def parse_datetime(text: str, fmt: str) -> datetime:
    """Київський момент за форматом `fmt`; те, що не читається, — `ParseError`."""
    try:
        return datetime.strptime(text, fmt).replace(tzinfo=TIMEZONE)
    except ValueError as error:
        raise ParseError(f"unreadable date and time {text!r}: {error}") from error


def stamp_from_time(hour: int, minute: int, current: datetime) -> datetime:
    """`time_of_day_stamp`, де час, якого не буває на годиннику, — це `ParseError`."""
    try:
        return time_of_day_stamp(hour, minute, current)
    except ValueError as error:
        raise ParseError(f"unreadable time {hour}:{minute:02d}: {error}") from error


def has_intervals(text: str) -> bool:
    return INTERVAL_PATTERN.search(text) is not None


def with_quiet_queues(
    queues: Mapping[str, str], unknown: Collection[str] = ()
) -> dict[str, str]:
    """Повний список називає лише черги з відключеннями: решта на живленні, крім
    `unknown`."""
    return {
        queue: queues.get(queue, ON_DAY)
        for queue in sorted(set(QUEUES) - set(unknown) | queues.keys())
    }
