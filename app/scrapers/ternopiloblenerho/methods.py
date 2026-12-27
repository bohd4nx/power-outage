import base64
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from urllib.parse import urlencode

from app.regions import Region
from app.schedules import QUEUES, UNKNOWN_DAY, RegionSchedule
from app.scrapers import ParseError, make_schedule, parse_json
from app.scrapers.ternopiloblenerho.constants import (
    API_URL,
    KEY_HEADER,
    STATES,
    TIMES,
)
from app.scrapers.ternopiloblenerho.schemas import GRAPHS_ADAPTER, Graph, QueueTimes
from app.utils.dates import TIMEZONE


def query_url(queue: str, address: str, current: date) -> str:
    """Те саме вікно, що просить сайт: від учорашнього полудня до кінця завтра."""
    query = urlencode(
        {
            "after": f"{current - timedelta(days=1)}T12:00:00+00:00",
            "before": f"{current + timedelta(days=2)}T00:00:00+00:00",
            "group[]": queue,
            "time": address.replace("/", ""),
        }
    )
    return f"{API_URL}?{query}"


def key_header(address: str) -> dict[str, str]:
    return {KEY_HEADER: base64.b64encode(address.encode()).decode()}


def parse_graphs(text: str) -> list[Graph]:
    return parse_json(GRAPHS_ADAPTER, text, "schedule").members or []


def queue_slots(queue: QueueTimes) -> str:
    try:
        return "".join(STATES[queue.times[time]] for time in TIMES)
    except KeyError as error:
        raise ParseError(f"unknown time or state {error}") from error


def build_schedule(
    graphs: Iterable[Graph], region: Region, current: date
) -> RegionSchedule | None:
    """Черга, про яку жодна адреса не відповіла, лишається невідомою."""
    days: dict[date, dict[str, str]] = {}
    created: list[datetime] = []
    for graph in sorted(graphs, key=lambda graph: graph.created_at):
        if not current <= graph.day <= current + timedelta(days=1):
            continue
        created.append(graph.created_at.replace(tzinfo=TIMEZONE))
        queues = days.setdefault(graph.day, dict.fromkeys(QUEUES, UNKNOWN_DAY))
        for queue, times in graph.queues.items():
            # Бувають варіанти на кшталт «6.2#Пд»: чи збігається їхній графік зі
            # звичайною чергою, невідомо.
            if queue in QUEUES:
                queues[queue] = queue_slots(times)
    if not days:
        return None
    return make_schedule(region=region, updated_at=max(created), days=days)
