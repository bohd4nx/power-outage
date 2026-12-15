from datetime import date, datetime

from app.regions import Region
from app.schedules import RegionSchedule, slots_string
from app.scrapers import ParseError, make_schedule, parse_json
from app.scrapers.kirovohradoblenergo.constants import (
    MONTHS,
    POST_LINK_PATTERN,
    SITE_URL,
    SLOT_STATES,
    SLOT_TIMES,
    TOKEN_PATTERN,
)
from app.scrapers.kirovohradoblenergo.enums import SlotValue
from app.scrapers.kirovohradoblenergo.schemas import GRAPHS_ADAPTER
from app.utils.dates import kyiv_date, today_and_tomorrow


def extract_token(html: str) -> str:
    match = TOKEN_PATTERN.search(html)
    if not match:
        raise ParseError("the page carries no ajax token: layout changed")
    return match.group(1)


def times_to_slots(times: dict[str, str]) -> str:
    try:
        return slots_string(SLOT_STATES[SlotValue(times[slot])] for slot in SLOT_TIMES)
    except (KeyError, ValueError) as error:
        raise ParseError(f"unexpected slot data: {error!r}") from error


def build_schedule(
    text: str, region: Region, current: datetime
) -> RegionSchedule | None:
    """Ендпоінт не має ні дати, ні часу оновлення, тож графік записано на сьогодні з
    моментом читання."""
    response = parse_json(GRAPHS_ADAPTER, text, "graphs")
    if not response.success or not response.data:
        return None

    return make_schedule(
        region=region,
        updated_at=current,
        days={
            kyiv_date(current): {
                queue: times_to_slots(graph.times)
                for queue, graph in response.data.items()
            }
        },
    )


def find_post(index: str, current: date) -> str | None:
    """Адреса найновішого допису про сьогодні чи завтра; None, якщо їх немає."""
    wanted = today_and_tomorrow(current)
    days = {}
    for month, day, year in POST_LINK_PATTERN.findall(index):
        if month in MONTHS:
            days[date(int(year), MONTHS[month], int(day))] = (
                f"{SITE_URL}/warning/outage-forecast-{month}-{day}-{year}"
            )
    posted = [day for day in days if day in wanted]
    return days[max(posted)] if posted else None
