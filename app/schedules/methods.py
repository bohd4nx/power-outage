from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime
from itertools import pairwise

from app.database.schedules import CurrentSnapshot
from app.regions import Freshness, Region, freshness_of, is_stale
from app.schedules.constants import SLOT, SLOT_MINUTES, SLOTS_PER_DAY, UNKNOWN_DAY
from app.schedules.enums import Day, Power, PowerState
from app.schedules.exceptions import (
    NoDaysError,
    NoSchedulesYetError,
    QueueNotFoundError,
    RegionDaysNotFoundError,
    RegionNotFoundError,
)
from app.schedules.schemas import (
    QueueOutlook,
    RegionSchedule,
    RegionScheduleResponse,
    SourceSchedule,
)
from app.sources import source_rank, stale_after
from app.utils.dates import TIMEZONE, start_of_day, today_and_tomorrow

Providers = list[tuple[CurrentSnapshot, RegionSchedule]]


def slots_string(states: Iterable[PowerState]) -> str:
    """Збережений вигляд доби: один символ на 30-хвилинний слот."""
    return "".join(str(state.value) for state in states)


def slots_from_ranges(ranges: Iterable[tuple[int, int, PowerState]]) -> str:
    """Доба зі світлом поза проміжками `(початок, кінець, стан)` у хвилинах від
    опівночі; `ValueError`, якщо проміжок поза добою чи не на межі півгодини.
    """
    slots = [PowerState.ON] * SLOTS_PER_DAY
    for start, end, state in ranges:
        first, remainder = divmod(start, SLOT_MINUTES)
        last, tail = divmod(end, SLOT_MINUTES)
        # Округлення показало б клієнту не той графік.
        if remainder or tail or not 0 <= first < last <= SLOTS_PER_DAY:
            raise ValueError(f"invalid range {start}-{end} minutes")
        slots[first:last] = [state] * (last - first)
    return slots_string(slots)


Timeline = list[tuple[datetime, PowerState]]


def slot_timeline(days: Mapping[date, str]) -> Timeline:
    return [
        (start_of_day(day) + index * SLOT, PowerState(int(char)))
        for day, slots in sorted(days.items())
        for index, char in enumerate(slots)
    ]


def find_change(current: PowerState, later: Timeline) -> datetime | None:
    """Початок першого слота з відомим станом, іншим за `current`."""
    return next(
        (
            start
            for start, state in later
            if state is not PowerState.UNKNOWN and state is not current
        ),
        None,
    )


def find_outage(ahead: Timeline) -> tuple[datetime, datetime] | None:
    """Початок і кінець найближчого відключення; кінець — слот без нього
    або кінець опублікованих діб.
    """
    for (_, before), (start, state) in pairwise(ahead):
        if state is PowerState.OFF and before is not PowerState.OFF:
            end = next(
                (
                    later_start
                    for later_start, later_state in ahead
                    if later_start > start and later_state is not PowerState.OFF
                ),
                ahead[-1][0] + SLOT,
            )
            return start, end
    return None


def queue_outlook(
    region: Region,
    queue: str,
    source: str,
    status: Freshness,
    days: Mapping[date, str],
    moment: datetime,
) -> QueueOutlook:
    """Слот із невідомим станом не вважається зміною."""
    moment = moment.astimezone(TIMEZONE)
    ahead = [
        (start, state) for start, state in slot_timeline(days) if start + SLOT > moment
    ]
    current = ahead[0][1] if ahead else PowerState.UNKNOWN
    outage = find_outage(ahead)
    return QueueOutlook(
        region=region,
        queue=queue,
        source=source,
        status=status,
        at=moment,
        power=Power[current.name],
        changes_at=find_change(current, ahead[1:]),
        next_outage_start=outage[0] if outage else None,
        next_outage_end=outage[1] if outage else None,
    )


def queue_sort_key(name: str) -> tuple[int, ...]:
    return tuple(map(int, name.split(".")))


def day_window(current: date, day: Day | None = None) -> set[date]:
    """Доби, які може запитувати клієнт: сьогодні й завтра або лише запитана."""
    today, tomorrow = today_and_tomorrow(current)
    days = {Day.TODAY: today, Day.TOMORROW: tomorrow}
    return set(days.values()) if day is None else {days[day]}


def snapshot_status(snapshot: CurrentSnapshot, moment: datetime) -> Freshness:
    """`stale`, коли до провайдера, що стоїть за знімком, нещодавно не вдалося
    достукатися.
    """
    return freshness_of(snapshot.updated_at, snapshot.checked_at, moment, stale_after())


def rank_snapshots(
    snapshots: Sequence[CurrentSnapshot], moment: datetime
) -> list[CurrentSnapshot]:
    """Свіжі провайдери перед застарілими, далі за `SOURCE_PRIORITY`, далі новіші."""
    limit = stale_after()
    return sorted(
        snapshots,
        key=lambda snapshot: (
            is_stale(snapshot.checked_at, moment, limit),
            source_rank(snapshot.source),
            -snapshot.snapshot_id,
        ),
    )


def filter_queues(
    schedule: RegionSchedule, queues: Sequence[str]
) -> RegionSchedule | None:
    """Залишає лише запитані черги; нічого, якщо в області жодної з них немає."""
    days = {
        day: {queue: slots[queue] for queue in queues if queue in slots}
        for day, slots in schedule.days.items()
    }
    days = {day: slots for day, slots in days.items() if slots}
    return schedule.model_copy(update={"days": days}) if days else None


def select_days(
    schedule: RegionSchedule, wanted: set[date], window: set[date]
) -> RegionSchedule | None:
    """Запитані доби; відсутня доба має всі черги невідомими, а область без
    сьогодні й завтра — `None`.
    """
    known = {day: queues for day, queues in schedule.days.items() if day in window}
    if not known:
        return None

    queues = list(next(iter(known.values())))
    days = {
        day: known.get(day) or dict.fromkeys(queues, UNKNOWN_DAY)
        for day in sorted(wanted)
    }
    return schedule.model_copy(update={"days": days})


def serve_days(
    current: Mapping[Region, Sequence[CurrentSnapshot]],
    stored: Mapping[int, RegionSchedule],
    wanted: set[date],
    window: set[date],
) -> dict[Region, Providers]:
    """Провайдери кожної області з потрібними добами; області без жодної доби немає."""
    served: dict[Region, Providers] = {}
    for region, snapshots in sorted(current.items(), key=lambda item: item[0].value):
        providers = [
            (snapshot, found)
            for snapshot in snapshots
            if (found := select_days(stored[snapshot.snapshot_id], wanted, window))
        ]
        if providers:
            served[region] = providers
    return served


def narrow_queues(
    served: Mapping[Region, Providers], queues: Sequence[str]
) -> dict[Region, Providers]:
    """Лише запитані черги; провайдер чи область без жодної з них відпадають."""
    narrowed: dict[Region, Providers] = {}
    for region, providers in served.items():
        kept = [
            (snapshot, only)
            for snapshot, found in providers
            if (only := filter_queues(found, queues))
        ]
        if kept:
            narrowed[region] = kept
    return narrowed


def missing_queues(
    schedules: Sequence[RegionSchedule],
    regions: Sequence[Region],
    queues: Sequence[str],
) -> list[str]:
    """Пари `region/queue`, які запитували, але яких немає в `schedules`."""
    present = {
        (schedule.region, queue)
        for schedule in schedules
        for day in schedule.days.values()
        for queue in day
    }
    return [
        f"{region.value}/{queue}"
        for region in regions
        for queue in queues
        if (region, queue) not in present
    ]


def require_days(served: Mapping[Region, Providers], regions: Sequence[Region]) -> None:
    """Піднімає помилку для області без сьогодні й завтра або коли немає жодної."""
    dayless = [region.value for region in regions if region not in served]
    if dayless:
        raise RegionDaysNotFoundError(dayless)
    if not served:
        raise NoDaysError


def require_queues(
    served: Mapping[Region, Providers],
    regions: Sequence[Region],
    queues: Sequence[str],
) -> None:
    """Піднімає помилку, якщо в `served` бракує запитаної пари область/черга."""
    lost = missing_queues(
        [found for providers in served.values() for _, found in providers],
        regions,
        queues,
    )
    if lost:
        raise QueueNotFoundError(lost)


def require_served(
    current: Mapping[Region, Sequence[CurrentSnapshot]], regions: Sequence[Region]
) -> None:
    """Піднімає помилку, якщо названої області немає серед поточних або поточних
    немає взагалі.
    """
    absent = [region.value for region in regions if region not in current]
    if absent:
        raise RegionNotFoundError(absent)
    if not current:
        raise NoSchedulesYetError


def build_response(
    region: Region, providers: Providers, moment: datetime
) -> RegionScheduleResponse:
    """Перший провайдер зверху, решта — `alternatives`."""
    (first, schedule), *others = providers
    return RegionScheduleResponse(
        region=region,
        updated_at=schedule.updated_at,
        days=schedule.days,
        source=first.source,
        status=snapshot_status(first, moment),
        alternatives=[
            SourceSchedule(
                source=snapshot.source,
                updated_at=other.updated_at,
                days=other.days,
                status=snapshot_status(snapshot, moment),
            )
            for snapshot, other in others
        ],
    )
