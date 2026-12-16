from datetime import date, datetime

from selectolax.lexbor import LexborHTMLParser

from app.regions import Region
from app.schedules import SLOTS_PER_DAY, RegionSchedule, slots_string
from app.scrapers import DATE_FORMAT, ParseError, make_schedule, parse_datetime
from app.scrapers.chernivtsioblenergo.constants import (
    DATE_SELECTOR,
    GRID_SELECTOR,
    GROUP_ROW_PATTERN,
    STATES,
    UPDATED_FORMAT,
    UPDATED_SELECTOR,
)
from app.scrapers.chernivtsioblenergo.enums import SlotMark
from app.utils.dates import TIMEZONE
from app.utils.text import clean


def parse_day(tree: LexborHTMLParser) -> date:
    node = tree.css_first(DATE_SELECTOR)
    if node is None:
        raise ParseError("grid date not found: layout changed")
    return parse_datetime(clean(node.text()), DATE_FORMAT).date()


def parse_updated_at(tree: LexborHTMLParser, day: date) -> datetime:
    """Сітка каже «станом на 3:30»: час доби на власній даті сітки."""
    node = tree.css_first(UPDATED_SELECTOR)
    if node is None:
        raise ParseError("update time not found: layout changed")
    try:
        time_of_day = datetime.strptime(node.text().strip(), UPDATED_FORMAT).time()
    except ValueError as error:
        raise ParseError(f"unreadable update time: {error}") from error
    return datetime.combine(day, time_of_day, TIMEZONE)


def row_slots(row_html: str) -> str:
    """Інша кількість клітинок чи літера означає нову розмітку."""
    cells = LexborHTMLParser(row_html).css("u, o, s")
    if len(cells) != SLOTS_PER_DAY:
        raise ParseError(f"a group row has {len(cells)} cells, not {SLOTS_PER_DAY}")
    try:
        marks = [SlotMark(cell.text().strip()) for cell in cells]
    except ValueError as error:
        raise ParseError(f"unknown slot mark: {error}") from error
    return slots_string(STATES[mark] for mark in marks)


def parse_grid(tree: LexborHTMLParser) -> tuple[date, dict[str, str]]:
    if tree.css_first(GRID_SELECTOR) is None:
        raise ParseError("schedule grid not found: layout changed")
    day = parse_day(tree)
    groups = {}
    for row in tree.css(f"{GRID_SELECTOR} div[id^=inf]"):
        match = GROUP_ROW_PATTERN.fullmatch(row.attributes.get("id") or "")
        if match:
            groups[match.group(1)] = row_slots(row.html or "")
    if not groups:
        raise ParseError("no group rows in the grid")
    return day, groups


def build_schedule(
    html: str, region: Region, next_html: str | None = None
) -> RegionSchedule:
    """Завтрашня сітка без жодного відключення вважається неопублікованою, щоб не видати
    «світло є» за факт."""
    tree = LexborHTMLParser(html)
    day, groups = parse_grid(tree)
    days = {day: groups}

    if next_html is not None:
        next_tree = LexborHTMLParser(next_html)
        next_day, next_groups = parse_grid(next_tree)
        if next_day != day and any("2" in slots for slots in next_groups.values()):
            days[next_day] = next_groups

    return make_schedule(
        region=region,
        updated_at=parse_updated_at(tree, day),
        days=days,
    )
