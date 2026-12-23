from datetime import date, datetime

from app.regions import Region
from app.schedules import QUEUES, RegionSchedule
from app.scrapers import (
    DATE_FORMAT,
    DATE_TIME_FORMAT,
    ParseError,
    make_schedule,
    outages_to_slots,
    parse_datetime,
    parse_json,
)
from app.scrapers.ivanofrankivskoblenergo.constants import OUTAGE_STATUS
from app.scrapers.ivanofrankivskoblenergo.schemas import ENTRIES_ADAPTER


def build_schedule(answers: list[str], region: Region) -> RegionSchedule | None:
    """None, коли жодна черга нічого не опублікувала; доба, якої бракує в якійсь черзі,
    — `ParseError`."""
    days: dict[date, dict[str, str]] = {}
    updated_at: datetime | None = None
    for answer in answers:
        for entry in parse_json(ENTRIES_ADAPTER, answer, "queue schedule"):
            day = parse_datetime(entry.day, DATE_FORMAT).date()
            stamp = parse_datetime(entry.approved_at, DATE_TIME_FORMAT)
            updated_at = max(stamp, updated_at or stamp)
            for queue, intervals in entry.queues.items():
                if any(item.status != OUTAGE_STATUS for item in intervals):
                    raise ParseError(f"unknown status in queue {queue}")
                days.setdefault(day, {})[queue] = outages_to_slots(
                    [(item.start, item.end) for item in intervals]
                )
    if updated_at is None:
        return None
    for day, queues in days.items():
        if len(queues) != len(QUEUES):
            raise ParseError(f"{day} is published for {len(queues)} queues only")
    return make_schedule(region, updated_at, days)
