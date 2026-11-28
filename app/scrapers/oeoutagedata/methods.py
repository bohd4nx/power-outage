from datetime import date

from app.regions import Region
from app.schedules import RegionSchedule
from app.scrapers import parse_json
from app.scrapers.dtek import build_schedule
from app.scrapers.oeoutagedata.schemas import FILE_ADAPTER


def parse_file(text: str, region: Region, day: date) -> RegionSchedule | None:
    """None, коли в дзеркала немає актуального графіка: воно вічно зберігає останній."""
    mirror = parse_json(FILE_ADAPTER, text, "mirror file")
    if not mirror.fact.data:
        return None

    schedule = build_schedule(mirror.fact, region)
    if max(schedule.days) < day:
        return None
    return schedule.model_copy(update={"updated_at": mirror.last_updated})
