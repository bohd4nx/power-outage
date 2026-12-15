from datetime import date, datetime

from selectolax.lexbor import LexborHTMLParser, LexborNode

from app.regions import Region
from app.scrapers import (
    QUEUE_INTERVALS_PATTERN,
    DayPost,
    ParseError,
    ScrapeResult,
    day_post,
    schedule_from_posts,
    stamp_from_time,
    with_quiet_queues,
)
from app.scrapers.zaporizhzhiaoblenergo.constants import (
    ARTICLE_SELECTOR,
    QUEUE_MENTION,
    UPDATED_PATTERN,
)
from app.utils.dates import today_and_tomorrow
from app.utils.text import clean, text_of


def parse_article(article: LexborNode, current: datetime) -> DayPost | None:
    """Графік доби з допису: добу називає заголовок, час оновлення — його дужки, а
    черги, яких допис не згадує, мають світло.
    """
    heading = article.css_first("h2")
    body = article.css_first(".content")
    if heading is None or body is None:
        raise ParseError("post layout changed: no heading or text")
    title = text_of(heading)
    updated = UPDATED_PATTERN.search(title)
    # Перший допис доби («16 ЛИСТОПАДА ... ДІЯТИМУТЬ ГПВ») часу оновлення не має.
    stamp = (
        stamp_from_time(int(updated.group(1)), int(updated.group(2)), current)
        if updated
        else current
    )
    text = text_of(body)
    post = day_post(title, text, stamp, current)
    if post is None:
        return None
    return post.model_copy(
        update={
            "intro": clean(f"{post.intro} {closing_text(text)}"),
            "queues": with_quiet_queues(post.queues, QUEUE_MENTION.findall(text)),
        }
    )


def closing_text(text: str) -> str:
    """Текст після останньої черги: саме там допис попереджає про ГАВ/СГАВ."""
    *_, last = QUEUE_INTERVALS_PATTERN.finditer(text)
    return text[last.end() :]


def build_result(html: str, region: Region, current: datetime) -> ScrapeResult:
    """Найновіший допис на сьогодні й завтра; час у дужках без дати не годиться для
    впорядкування старих дописів."""
    posts = [
        parse_article(article, current)
        for article in LexborHTMLParser(html).css(ARTICLE_SELECTOR)
    ]
    if posts and not any(posts):
        raise ParseError("posts found but none lists queues: layout changed")

    wanted = today_and_tomorrow(current.date())
    newest: dict[date, DayPost] = {}
    for post in posts:
        if post is not None and post.day in wanted and post.day not in newest:
            newest[post.day] = post
    return schedule_from_posts(region, list(newest.values()), current.date())
