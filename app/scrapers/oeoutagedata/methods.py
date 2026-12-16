from datetime import date, datetime, timedelta

from app.regions import Region
from app.schedules import RegionSchedule
from app.scrapers import parse_json
from app.scrapers.dtek import build_schedule
from app.scrapers.oeoutagedata.schemas import FILE_ADAPTER, MirrorFile
from app.utils.dates import TIMEZONE

# Наскільки `lastUpdated` може розходитися з `fact.update`, описуючи той самий запис.
SAME_WRITE = timedelta(minutes=10)


def written_at(mirror: MirrorFile) -> datetime:
    """Один із записувачів дзеркала ставить київський час із позначкою `Z`: такий час
    збігається з `fact.update` цифрами, а справжній UTC відстає на зсув поясу.
    """
    local = mirror.last_updated.replace(tzinfo=TIMEZONE)
    if abs(local - mirror.fact.update) <= SAME_WRITE:
        return local
    return mirror.last_updated


def parse_file(text: str, region: Region, day: date) -> RegionSchedule | None:
    """None, коли в дзеркала немає актуального графіка: воно вічно зберігає останній."""
    mirror = parse_json(FILE_ADAPTER, text, "mirror file")
    if not mirror.fact.data:
        return None

    schedule = build_schedule(mirror.fact, region)
    if max(schedule.days) < day:
        return None
    return schedule.model_copy(update={"updated_at": written_at(mirror)})
