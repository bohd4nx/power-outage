import time
from datetime import datetime, timedelta
from urllib.parse import urljoin

from selectolax.lexbor import LexborHTMLParser

from app.notices import Notice, most_urgent
from app.regions import Region
from app.scrapers import DayPost, ParseError, alert_notice, day_post
from app.scrapers.kharkivoblenergo.constants import (
    ALERT_TITLE,
    NEWS_PAGES,
    NEWS_URL,
    NOT_AN_ALERT,
    SCHEDULE_TITLE,
    TITLE_ROOT,
    URL,
)
from app.scrapers.kharkivoblenergo.schemas import NewsItem
from app.utils.dates import find_day, today_and_tomorrow
from app.utils.text import html_text, text_of


def news_urls() -> list[str]:
    """Сторінки стрічки новин. Параметр `_` обходить кеш Cloudflare (до 45 хвилин): без
    нього новий допис про графік читався б із запізненням.
    """
    stamp = int(time.time())
    return [f"{NEWS_URL}?page={page}&_={stamp}" for page in range(NEWS_PAGES)]


def parse_news(html: str) -> list[NewsItem]:
    items: dict[str, NewsItem] = {}
    for cell in LexborHTMLParser(html).css("td.views-field-field-datanews"):
        link = cell.css_first("a[href]")
        stamp = cell.css_first("time[datetime]")
        if link is None or stamp is None:
            continue
        title = text_of(link)
        if not TITLE_ROOT.search(title):
            continue
        href = link.attributes.get("href") or ""
        try:
            day = datetime.fromisoformat(stamp.attributes.get("datetime") or "").date()
        except ValueError as exc:
            raise ParseError(f"unexpected Kharkiv news date: {exc}") from exc
        url = urljoin(URL, href)
        items.setdefault(url, NewsItem(title=title, url=url, day=day))
    return list(items.values())


def schedule_items(items: list[NewsItem], current: datetime) -> list[NewsItem]:
    wanted = set(today_and_tomorrow(current.date()))
    return [
        item
        for item in items
        if SCHEDULE_TITLE.search(item.title)
        and find_day(item.title, current.date()) in wanted
    ]


def alert_items(items: list[NewsItem], current: datetime) -> list[NewsItem]:
    """Дописи про аварійні графіки, опубліковані не раніше вчорашнього дня."""
    earliest = current.date() - timedelta(days=1)
    return [
        item
        for item in items
        if ALERT_TITLE.search(item.title)
        and not NOT_AN_ALERT.search(item.title)
        and earliest <= item.day <= current.date()
    ]


def post_body(html: str) -> str:
    body = LexborHTMLParser(html).css_first("article div.field--name-body")
    if body is None:
        raise ParseError("Kharkiv post has no body")
    return html_text(body.html or "")


def parse_posts(
    bodies: list[tuple[NewsItem, str]], current: datetime
) -> list[DayPost | None]:
    """Часу оновлення сайт не називає, тож це момент зчитування."""
    return [day_post(item.title, body, current, current) for item, body in bodies]


def parse_alert(
    bodies: list[tuple[NewsItem, str]], region: Region, current: datetime
) -> Notice | None:
    """Найтерміновіше оголошення про аварійні графіки; None, коли такого допису немає
    чи він скасовує режим.
    """
    notices = []
    for item, body in bodies:
        notice = alert_notice(region, f"{item.title}. {body}", current.date())
        if notice:
            notices.append(notice)
    return most_urgent(notices)
