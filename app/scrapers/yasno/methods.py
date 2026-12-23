from datetime import date

from app.regions import Region
from app.schedules import (
    RegionSchedule,
)
from app.scrapers import make_schedule, ranges_to_slots
from app.scrapers.yasno.constants import (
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
    """Збирає графік із днів зі статусом графіка; без таких днів повертає `None`."""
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
