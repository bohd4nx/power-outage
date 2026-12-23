from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta

from app.regions.enums import Freshness, Region, RegionSort
from app.regions.schemas import RegionFilters, RegionInfo, RegionName
from app.utils.text import ukrainian_sort_key

# Спершу області з графіком, серед них найсвіжіші першими.
STATUS_ORDER = {Freshness.FRESH: 0, Freshness.STALE: 1, Freshness.NO_DATA: 2}


def is_stale(
    checked_at: datetime | None, now: datetime, stale_after: timedelta
) -> bool:
    """Область, яку жодного разу не перевіряли, застаріла; перевірена рівно
    `stale_after` тому — ні.
    """
    return checked_at is None or now - checked_at > stale_after


def freshness_of(
    updated_at: datetime | None,
    checked_at: datetime | None,
    now: datetime,
    stale_after: timedelta,
) -> Freshness:
    if updated_at is None:
        return Freshness.NO_DATA
    return (
        Freshness.STALE if is_stale(checked_at, now, stale_after) else Freshness.FRESH
    )


def build_regions(
    names: Mapping[Region, RegionName],
    updated_at: Mapping[Region, datetime],
    checked_at: Mapping[Region, datetime],
    sources: Mapping[Region, Sequence[str]],
    now: datetime,
    stale_after: timedelta,
    filters: RegionFilters | None = None,
) -> list[RegionInfo]:
    """Області з `names`, звужені `filters`; назви сортуються за українським
    алфавітом, бо порядок кодових точок ставить «і», «ї», «є», «ґ» після «я».
    """
    filters = filters or RegionFilters()
    regions = (
        RegionInfo(
            region=region,
            name_ua=name.ua,
            name_en=name.en,
            has_schedule=region in updated_at,
            sources=list(sources.get(region, ())),
            status=freshness_of(
                updated_at.get(region), checked_at.get(region), now, stale_after
            ),
            updated_at=updated_at.get(region),
            checked_at=checked_at.get(region),
        )
        for region, name in names.items()
    )
    return sorted(
        (info for info in regions if matches_filters(info, filters)),
        key=lambda info: sort_key(info, filters.sort),
    )


def matches_filters(info: RegionInfo, filters: RegionFilters) -> bool:
    return filters.has_schedule in (None, info.has_schedule) and filters.status in (
        None,
        info.status,
    )


def sort_key(info: RegionInfo, sort: RegionSort) -> tuple[object, ...]:
    name = ukrainian_sort_key(info.name_ua)
    if sort is RegionSort.NAME:
        return (name,)
    if sort is RegionSort.REGION:
        return (info.region.value,)
    if sort is RegionSort.UPDATED_AT:
        stamp = info.updated_at
        return (stamp is None, -stamp.timestamp() if stamp else 0.0, name)
    return (STATUS_ORDER[info.status], name)
