from datetime import date, datetime

from selectolax.lexbor import LexborHTMLParser

from app.regions import Region
from app.schedules import RegionSchedule
from app.scrapers import (
    DATE_FORMAT,
    ParseError,
    has_intervals,
    intervals_to_slots,
    make_schedule,
    parse_datetime,
)
from app.scrapers.rivneoblenergo.constants import (
    DATE_CELL,
    PENDING,
    TABLE_MARKER,
)
from app.utils.text import text_of


def read_rows(html: str) -> list[list[str]]:
    table = next(
        (t for t in LexborHTMLParser(html).css("table") if TABLE_MARKER in t.text()),
        None,
    )
    if table is None:
        raise ParseError("schedule table not found: layout changed")
    return [[text_of(cell) for cell in row.css("td,th")] for row in table.css("tr")]


def read_queues(rows: list[list[str]]) -> list[str]:
    header = next((row for row in rows if row and row[0] == TABLE_MARKER), None)
    if header is None:
        raise ParseError("sub-queue header not found: layout changed")
    if len(header) == 1:
        raise ParseError("sub-queue header lists no queues: layout changed")
    return header[1:]


def row_slots(queues: list[str], row: list[str]) -> dict[str, str]:
    slots: dict[str, str] = {}
    for queue, cell in zip(queues, row[1:], strict=True):
        if cell and not has_intervals(cell):
            raise ParseError(f"unexpected cell {cell!r} for {queue} on {row[0]}")
        slots[queue] = intervals_to_slots(cell)
    return slots


def build_schedule(
    html: str, region: Region, current: datetime
) -> RegionSchedule | None:
    """None, поки жодна дата не має проміжків; порожня клітинка опублікованої доби —
    черга без відключень."""
    rows = read_rows(html)
    queues = read_queues(rows)

    days: dict[date, dict[str, str]] = {}
    for row in rows:
        if not row or not DATE_CELL.fullmatch(row[0]):
            continue
        if len(row) != len(queues) + 1:
            raise ParseError(
                f"row {row[0]} has {len(row)} cells, header {len(queues) + 1}"
            )
        day = parse_datetime(row[0], DATE_FORMAT).date()
        if day < current.date() or all(cell in (PENDING, "") for cell in row[1:]):
            continue
        days[day] = row_slots(queues, row)
    if not days:
        return None

    return make_schedule(region=region, updated_at=current, days=days)
