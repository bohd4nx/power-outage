import logging
from datetime import date, datetime

from app.regions import Region
from app.schedules import (
    SLOT_MINUTES,
    SLOTS_PER_DAY,
    PowerState,
    RegionSchedule,
    slots_string,
)
from app.scrapers import ParseError, make_schedule, parse_json
from app.scrapers.mykolaivoblenergo.constants import PRECEDENCE, SLOT_STATES, SOURCE
from app.scrapers.mykolaivoblenergo.schemas import (
    QUEUES_ADAPTER,
    SCHEDULES_ADAPTER,
    SLOTS_ADAPTER,
    ScheduleItem,
    SeriesItem,
)
from app.utils.dates import kyiv_date

logger = logging.getLogger(__name__)

type Grid = dict[str, list[PowerState]]


def mark_outage(
    grid: Grid, name: str, entry: SeriesItem, slot_of: dict[int, int]
) -> None:
    """Де клітинка вже зайнята, лишається певніше відключення."""
    if entry.time_series_id not in slot_of:
        raise ParseError(f"unknown time slot {entry.time_series_id}")
    index = slot_of[entry.time_series_id]
    state = SLOT_STATES[entry.type]
    grid[name][index] = max(grid[name][index], state, key=PRECEDENCE.__getitem__)


def read_grids(
    schedules: list[ScheduleItem], name_of: dict[int, str], slot_of: dict[int, int]
) -> tuple[dict[date, Grid], list[datetime], set[int]]:
    """Сітки по добах, моменти оновлення записів і id черг, яких немає в `name_of`."""
    grids: dict[date, Grid] = {}
    stamps: list[datetime] = []
    unread: set[int] = set()
    for item in schedules:
        grid = grids.setdefault(
            kyiv_date(item.start),
            {name: [PowerState.ON] * SLOTS_PER_DAY for name in name_of.values()},
        )
        for entry in item.series:
            name = name_of.get(entry.outage_queue_id)
            if name is None:
                unread.add(entry.outage_queue_id)
                continue
            mark_outage(grid, name, entry, slot_of)
            stamps.append(entry.updated_at)
    return grids, stamps, unread


def build_schedule(
    queues_json: str,
    slots_json: str,
    schedules_json: str,
    region: Region,
    fallback_updated_at: datetime,
) -> RegionSchedule | None:
    """None, якщо жодної доби немає; слот без запису — світло є, бо API повертає лише
    відключення."""
    queues = parse_json(QUEUES_ADAPTER, queues_json, "queues")
    slots = parse_json(SLOTS_ADAPTER, slots_json, "time slots")
    schedules = parse_json(SCHEDULES_ADAPTER, schedules_json, "schedules")
    if not schedules:
        return None

    slot_of = {
        slot.id: (slot.start.hour * 60 + slot.start.minute) // SLOT_MINUTES
        for slot in slots
    }
    name_of = {queue.id: queue.name for queue in queues}
    grids, stamps, unread = read_grids(schedules, name_of, slot_of)

    if unread:
        # Оператор має ще черги цілих номерів (тип 1) і ГАВ (тип 2): що означає їхній
        # запис у графіку, невідомо, доки його не буде видно.
        logger.warning(
            "%s/%s: schedule lists unread queues %s",
            SOURCE,
            region.value,
            sorted(unread),
        )

    return make_schedule(
        region=region,
        updated_at=max(stamps, default=fallback_updated_at),
        days={
            day: {name: slots_string(states) for name, states in grid.items()}
            for day, grid in grids.items()
        },
    )
