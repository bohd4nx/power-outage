from datetime import date

from app.notices import Notice, build_notice
from app.regions import Region
from app.schedules import (
    RegionSchedule,
)
from app.scrapers import make_schedule, ranges_to_slots
from app.scrapers.yasno.constants import (
    EMERGENCY_STATUS,
    EMERGENCY_TEXT,
    SCHEDULE_STATUS,
    SLOT_STATES,
)
from app.scrapers.yasno.schemas import Day, Group


def day_slots(day: Day) -> str:
    """Проміжок має починатися й закінчуватися на півгодині."""
    return ranges_to_slots(
        (stretch.start, stretch.end, SLOT_STATES[stretch.type]) for stretch in day.slots
    )


def build_schedule(groups: dict[str, Group], region: Region) -> RegionSchedule | None:
    days: dict[date, dict[str, str]] = {}
    for name, group in groups.items():
        for day in (group.today, group.tomorrow):
            if day.status == SCHEDULE_STATUS and day.slots:
                days.setdefault(day.on, {})[name] = day_slots(day)
    if not days:
        return None

    return make_schedule(
        region=region,
        updated_at=max(group.updated_on for group in groups.values()),
        days=days,
    )


def is_withdrawn(groups: dict[str, Group]) -> bool:
    """Yasno зняла графік: є екстрена доба, а жодна доба не має графіка. Доба, що ще
    чекає на графік (`WaitingForSchedule`), зняттям не є.
    """
    days = [day for group in groups.values() for day in (group.today, group.tomorrow)]
    return any(day.status == EMERGENCY_STATUS for day in days) and not any(
        day.status == SCHEDULE_STATUS and day.slots for day in days
    )


def extract_notice(
    groups: dict[str, Group], region: Region, current: date
) -> Notice | None:
    """Екстрене оголошення з усіма добами, які Yasno так позначила, інакше None."""
    days = sorted(
        {
            day.on
            for group in groups.values()
            for day in (group.today, group.tomorrow)
            if day.status == EMERGENCY_STATUS
        }
    )
    if not days:
        return None
    named = " та ".join(f"{day:%d.%m.%Y}" for day in days)
    return build_notice(region, EMERGENCY_TEXT.format(days=named), current)
