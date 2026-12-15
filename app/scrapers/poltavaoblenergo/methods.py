from datetime import date, datetime

from selectolax.lexbor import LexborHTMLParser, LexborNode

from app.schedules import SLOTS_PER_DAY, PowerState, slots_string
from app.scrapers import DayPost, ParseError
from app.scrapers.poltavaoblenergo.constants import (
    CELL_SELECTOR,
    CELL_STATES,
    NOTICE_END,
    NOTICE_SELECTOR,
    QUEUE_SELECTOR,
    TABLE_SELECTOR,
    UPDATED_PATTERN,
)
from app.utils.dates import MONTHS, TIMEZONE
from app.utils.text import clean, text_of


def cell_state(cell: LexborNode) -> PowerState:
    classes = (cell.attributes.get("class") or "").split()
    for name, state in CELL_STATES.items():
        if name in classes:
            return state
    raise ParseError(f"unknown cell colour {classes}")


def parse_updated_at(text: str, current: datetime) -> datetime:
    """Час оновлення з кінця відповіді, інакше час читання."""
    match = UPDATED_PATTERN.search(text)
    month = MONTHS.get(match.group(2).lower()) if match else None
    if match is None or month is None:
        return current
    day, year, hour, minute = (int(match.group(i)) for i in (1, 3, 4, 5))
    try:
        return datetime(year, month, day, hour, minute, tzinfo=TIMEZONE)
    except ValueError as error:
        raise ParseError(f"invalid update time {match.group(0)!r}: {error}") from error


def read_queues(table: LexborNode) -> dict[str, str]:
    queues: dict[str, str] = {}
    for row in table.css("tr"):
        label = row.css_first(QUEUE_SELECTOR)
        if label is None:
            continue
        cells = row.css(CELL_SELECTOR)
        if len(cells) != SLOTS_PER_DAY:
            raise ParseError(f"a queue row has {len(cells)} cells, not {SLOTS_PER_DAY}")
        queues[clean(label.text())] = slots_string(cell_state(cell) for cell in cells)
    if not queues:
        raise ParseError("no queues in the chart")
    return queues


def parse_answer(html: str, day: date, current: datetime) -> DayPost | None:
    """Черги доби та оголошення; None, коли оператор нічого не опублікував на добу або
    лише оголошення без діаграми.
    """
    if not html.strip():
        return None
    tree = LexborHTMLParser(html)
    for node in tree.css("style,script"):
        node.decompose()
    notice = tree.css_first(NOTICE_SELECTOR)
    if notice is None:
        raise ParseError("answer layout changed: no announcement block")
    table = tree.css_first(TABLE_SELECTOR)
    if table is None:
        return None

    notice_text = text_of(notice)
    return DayPost(
        day=day,
        updated_at=parse_updated_at(notice_text, current),
        queues=read_queues(table),
        intro=notice_text.split(NOTICE_END)[0].strip(),
    )
