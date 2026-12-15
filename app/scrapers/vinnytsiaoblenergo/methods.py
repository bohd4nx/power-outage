from datetime import datetime

from selectolax.lexbor import LexborHTMLParser

from app.notices import Notice
from app.regions import Region
from app.scrapers import news_notices
from app.scrapers.vinnytsiaoblenergo.constants import (
    NEWS_BODY_SELECTOR,
    NEWS_DATE_SELECTOR,
    NEWS_ROW_SELECTOR,
    NEWS_TITLE_SELECTOR,
)
from app.utils.dates import find_day
from app.utils.text import text_of


def extract_news_notices(html: str, region: Region, current: datetime) -> list[Notice]:
    """Оголошення з новин про режим відключень, найновіші першими."""
    items = []
    for row in LexborHTMLParser(html).css(NEWS_ROW_SELECTOR):
        title = row.css_first(NEWS_TITLE_SELECTOR)
        date_node = row.css_first(NEWS_DATE_SELECTOR)
        body = row.css_first(NEWS_BODY_SELECTOR)
        published = find_day(text_of(date_node), current.date()) if date_node else None
        if title is not None and body is not None and published is not None:
            items.append((f"{text_of(title)}. {text_of(body)}", published))
    return news_notices(items, region, current.date())
