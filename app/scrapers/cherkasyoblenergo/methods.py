from datetime import datetime

from app.notices import Notice
from app.regions import Region
from app.scrapers import (
    ALERT_FRESH_FOR,
    UPDATE_PATTERN,
    DayPost,
    alert_notice,
    day_post,
    parse_json,
)
from app.scrapers.cherkasyoblenergo.constants import (
    ALERT_TITLE,
    POST_SLUG_PATTERN,
)
from app.scrapers.cherkasyoblenergo.schemas import (
    POST_ADAPTER,
    POST_LIST_ADAPTER,
)
from app.utils.dates import TIMEZONE, today_and_tomorrow
from app.utils.text import html_text


def find_slugs(text: str, current: datetime) -> list[str]:
    """Адреса містить лише день місяця, тож допис іншого місяця потрапляє у вибірку."""
    wanted = {day.day for day in today_and_tomorrow(current.date())}
    slugs: dict[str, None] = {}
    for item in parse_json(POST_LIST_ADAPTER, text, "Cherkasy posts").items:
        match = POST_SLUG_PATTERN.match(item.slug)
        if match and int(match.group(1)) in wanted:
            slugs[item.slug] = None
    return list(slugs)


def parse_post(text: str, current: datetime) -> DayPost | None:
    """None, якщо черг немає; час публікації сайт віддає за Києвом без зсуву."""
    post = parse_json(POST_ADAPTER, text, "Cherkasy post").data
    published_at = post.published_at
    published_at = (
        published_at.replace(tzinfo=TIMEZONE)
        if published_at.tzinfo is None
        else published_at.astimezone(TIMEZONE)
    )
    return day_post(
        post.title,
        html_text(post.content),
        published_at,
        current,
        UPDATE_PATTERN,
    )


def find_alert_slugs(text: str, current: datetime) -> list[str]:
    """Адреси дописів про ГАВ чи ГОП, опублікованих за останню добу."""
    return [
        item.slug
        for item in parse_json(POST_LIST_ADAPTER, text, "Cherkasy posts").items
        if ALERT_TITLE.search(item.title)
        and current - ALERT_FRESH_FOR
        <= item.published_at.replace(tzinfo=TIMEZONE)
        <= current
    ]


def parse_alert(text: str, region: Region, current: datetime) -> Notice | None:
    """Оголошення з допису про ГАВ чи ГОП; None, коли допис скасовує режим чи говорить
    про минулу добу.
    """
    post = parse_json(POST_ADAPTER, text, "Cherkasy post").data
    return alert_notice(
        region, f"{post.title}. {html_text(post.content)}", current.date()
    )
