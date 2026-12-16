from datetime import date, datetime, time, timedelta

from app.utils.dates.constants import (
    DATE_PATTERN,
    MIDNIGHT_GRACE_SECONDS,
    MONTH_DATE_PATTERN,
    MONTHS,
    RELATIVE_DAYS,
    TIMEZONE,
)


def now() -> datetime:
    return datetime.now(TIMEZONE)


def kyiv_date(moment: datetime) -> date:
    return moment.astimezone(TIMEZONE).date()


def start_of_day(day: date) -> datetime:
    return datetime.combine(day, time.min, TIMEZONE)


def today_and_tomorrow(current: date) -> tuple[date, date]:
    return current, current + timedelta(days=1)


def time_of_day_stamp(hour: int, minute: int, current: datetime) -> datetime:
    """Найпізніший момент із цим часом доби, який не в майбутньому: джерело, що каже
    «оновлено 23:00» без дати, після цього часу має на увазі минулу ніч.
    """
    stamp = current.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return stamp - timedelta(days=1) if stamp > current else stamp


def nearest_year(day: int, month: int, current: date) -> date | None:
    """Дата, найближча до `current`: у текстах операторів року немає."""
    candidates = []
    for shift in (-1, 0, 1):
        try:
            candidates.append(date(current.year + shift, month, day))
        except ValueError:  # 29 лютого в невисокосному році
            continue
    return min(candidates, key=lambda candidate: abs(candidate - current), default=None)


def find_day(text: str, current: date) -> date | None:
    """Доба, яку називає текст оператора: «dd.mm[.yyyy]», «dd <місяць>», інакше
    «сьогодні»/«завтра».
    """
    match = DATE_PATTERN.search(text)
    if match:
        day, month, year = match.groups()
        if year:
            try:
                return date(int(year), int(month), int(day))
            except ValueError:
                return None
        return nearest_year(int(day), int(month), current)

    named = MONTH_DATE_PATTERN.search(text.lower())
    if named:
        return nearest_year(int(named.group(1)), MONTHS[named.group(2)], current)

    lowered = text.lower()
    for word, offset in RELATIVE_DAYS.items():
        if word in lowered:
            return current + timedelta(days=offset)
    return None


def next_cycle_delay(interval: float, started: datetime, current: datetime) -> float:
    """Секунд до наступного циклу: решта інтервалу, але не пізніше за мить одразу після
    київської опівночі, що настає після `started`, тож за циклом, який почався до
    опівночі, іде цикл, що бачить нову добу.
    """
    midnight = start_of_day(kyiv_date(started) + timedelta(days=1))
    deadline = midnight + timedelta(seconds=MIDNIGHT_GRACE_SECONDS)
    regular = started + timedelta(seconds=interval)
    return max(0.0, (min(regular, deadline) - current).total_seconds())
