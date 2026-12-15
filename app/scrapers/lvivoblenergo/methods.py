from datetime import date, datetime

from selectolax.lexbor import LexborHTMLParser

from app.notices import Notice
from app.regions import Region
from app.schedules import RegionSchedule
from app.scrapers import (
    DATE_FORMAT,
    TIME_DATE_FORMAT,
    ParseError,
    make_schedule,
    news_notice,
    outages_to_slots,
    parse_datetime,
    parse_json,
)
from app.scrapers.lvivoblenergo.constants import (
    DAY_PATTERN,
    GROUP_PATTERN,
    OUTAGE_PATTERN,
    POWER_ON_TEXT,
    STAMP_PATTERN,
)
from app.scrapers.lvivoblenergo.schemas import (
    MENU_ITEM_ADAPTER,
    NEWS_ADAPTER,
)
from app.utils.dates import kyiv_date
from app.utils.text import clean


def read_queues(lines: list[str]) -> dict[str, str]:
    queues: dict[str, str] = {}
    for line in lines:
        match = GROUP_PATTERN.fullmatch(line)
        if not match:
            continue
        queue, body = match.groups()
        outages = OUTAGE_PATTERN.findall(body)
        if not outages and POWER_ON_TEXT not in body:
            raise ParseError(f"unreadable line for queue {queue}: {body!r}")
        queues[queue] = outages_to_slots(outages)
    if not queues:
        raise ParseError("no queue lines found in the schedule text")
    return queues


def parse_item(
    item_json: str,
) -> tuple[date, datetime, dict[str, str]] | None:
    """None, коли оператор нічого в елементі не опублікував."""
    html = parse_json(MENU_ITEM_ADAPTER, item_json, "menu item").html
    if not html.strip():
        return None

    lines = [clean(node.text()) for node in LexborHTMLParser(html).css("p")]
    text = "\n".join(lines)
    day_match = DAY_PATTERN.search(text)
    stamp_match = STAMP_PATTERN.search(text)
    if not day_match or not stamp_match:
        raise ParseError("day or update time not found in the schedule text")

    return (
        parse_datetime(day_match.group(1), DATE_FORMAT).date(),
        parse_datetime(stamp_match.group(1), TIME_DATE_FORMAT),
        read_queues(lines),
    )


def build_schedule(items_json: list[str], region: Region) -> RegionSchedule | None:
    """Доба, названа двічі, бере новіший «станом на»; None, коли графіка немає."""
    found: dict[date, tuple[datetime, dict[str, str]]] = {}
    for item_json in items_json:
        parsed = parse_item(item_json)
        if parsed is None:
            continue
        day, stamp, queues = parsed
        if day not in found or stamp > found[day][0]:
            found[day] = (stamp, queues)
    if not found:
        return None
    return make_schedule(
        region=region,
        updated_at=max(stamp for stamp, _ in found.values()),
        days={day: queues for day, (_, queues) in found.items()},
    )


def extract_notice(news_json: str, region: Region, current: date) -> Notice | None:
    """Найтерміновіше оголошення про режим серед свіжих новин; None, коли їх немає.
    Читається лише заголовок: текст реклами застосунку теж називає аварійні відключення.
    """
    items = [
        (item.title, kyiv_date(item.published))
        for item in parse_json(NEWS_ADAPTER, news_json, "news")
    ]
    return news_notice(items, region, current)
