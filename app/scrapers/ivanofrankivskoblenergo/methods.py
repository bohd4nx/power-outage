from datetime import date, datetime

from selectolax.lexbor import LexborHTMLParser

from app.notices import Notice
from app.regions import Region
from app.schedules import QUEUES, RegionSchedule
from app.scrapers import (
    DATE_FORMAT,
    DATE_TIME_FORMAT,
    ParseError,
    make_schedule,
    news_notice,
    outages_to_slots,
    parse_datetime,
    parse_json,
)
from app.scrapers.ivanofrankivskoblenergo.constants import (
    ARTICLE_DATE_SELECTOR,
    ARTICLE_SELECTOR,
    ARTICLE_TITLE_SELECTOR,
    OUTAGE_STATUS,
)
from app.scrapers.ivanofrankivskoblenergo.schemas import ENTRIES_ADAPTER
from app.utils.dates import find_day
from app.utils.text import text_of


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


def extract_notice(html: str, region: Region, current: date) -> Notice | None:
    """Найтерміновіше оголошення про режим серед свіжих статей; None, коли їх немає."""
    items = []
    for article in LexborHTMLParser(html).css(ARTICLE_SELECTOR):
        title = article.css_first(ARTICLE_TITLE_SELECTOR)
        stamp = article.css_first(ARTICLE_DATE_SELECTOR)
        # Дату розбито тегами: «19 .11.2026».
        published = (
            find_day("".join(text_of(stamp).split()), current) if stamp else None
        )
        if title is not None and published is not None:
            items.append((text_of(title), published))
    return news_notice(items, region, current)
