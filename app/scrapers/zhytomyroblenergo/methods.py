from datetime import date, datetime

from selectolax.lexbor import LexborHTMLParser, LexborNode

from app.notices import Notice, build_notice
from app.regions import Region
from app.schedules import SLOTS_PER_DAY, PowerState, RegionSchedule, slots_string
from app.scrapers import (
    DATE_FORMAT,
    TIME_DATE_FORMAT,
    ParseError,
    make_schedule,
    parse_datetime,
)
from app.scrapers.zhytomyroblenergo.constants import (
    BACKGROUND_PATTERN,
    DATE_LABEL,
    NOTICE_MARKER,
    NOTICE_SELECTOR,
    NOTICE_TAIL,
    QUEUE_LABEL,
    STATE_BY_COLOR,
    UPDATED_PATTERN,
)
from app.utils.text import clean


def cells_of(row: LexborNode) -> list[LexborNode]:
    """Власні клітинки рядка; вкладені в них таблиці до рядка не належать."""
    return [cell for cell in row.iter(include_text=False) if cell.tag in ("td", "th")]


def slot_state(cell: LexborNode) -> PowerState:
    """Невідомий колір — це зміна розмітки."""
    match = BACKGROUND_PATTERN.search(cell.attributes.get("style") or "")
    color = match.group(1).strip().lower() if match else ""
    if color not in STATE_BY_COLOR:
        raise ParseError(f"unknown slot colour {color!r}")
    return STATE_BY_COLOR[color]


def date_header(cells: list[LexborNode]) -> str | None:
    return next(
        (
            text
            for cell in cells
            if cell.attributes.get("colspan") == str(SLOTS_PER_DAY)
            and DATE_LABEL.fullmatch(text := clean(cell.text()))
        ),
        None,
    )


def queue_label(cells: list[LexborNode]) -> str | None:
    labels = (clean(cell.text()) for cell in cells[:3])
    return next((label for label in labels if QUEUE_LABEL.fullmatch(label)), None)


def extract_days(html: str) -> dict[date, dict[str, str]]:
    """Рядок із датою на всі 48 слотів починає добу; слоти черги — останні 48 клітинок
    рядка."""
    days: dict[date, dict[str, str]] = {}
    day: date | None = None
    for row in LexborHTMLParser(html).css("tr"):
        if len(row.css("tr")) != 1:  # рядок, що містить інші таблиці
            continue
        cells = cells_of(row)

        header = date_header(cells)
        if header:
            day = parse_datetime(header, DATE_FORMAT).date()
            continue

        queue = queue_label(cells)
        if queue and len(cells) > SLOTS_PER_DAY:
            if day is None:
                raise ParseError(f"queue {queue} comes before any date")
            days.setdefault(day, {})[queue] = slots_string(
                slot_state(cell) for cell in cells[-SLOTS_PER_DAY:]
            )
    return days


def extract_updated_at(html: str) -> datetime:
    match = UPDATED_PATTERN.search(html)
    if not match:
        raise ParseError("update time not found in the page")
    return parse_datetime(" ".join(match.groups()), TIME_DATE_FORMAT)


def build_schedule(html: str, region: Region) -> RegionSchedule:
    days = extract_days(html)
    if not days:
        raise ParseError("no schedule grid found in the page")
    return make_schedule(region=region, updated_at=extract_updated_at(html), days=days)


def extract_notice(html: str, region: Region, current: date) -> Notice | None:
    """None, коли на сторінці немає банера про те, що наказав НЕК."""
    for heading in LexborHTMLParser(html).css(NOTICE_SELECTOR):
        text = clean(heading.text())
        if NOTICE_MARKER in text.lower():
            return build_notice(region, text.split(NOTICE_TAIL)[0], current)
    return None
