from datetime import datetime
from itertools import pairwise

from selectolax.lexbor import LexborHTMLParser

from app.scrapers import (
    DATE_TIME_FORMAT,
    UPDATE_PATTERN,
    DayPost,
    ParseError,
    day_post,
    parse_datetime,
    remainder_slot,
    stamp_from_time,
    with_quiet_queues,
)
from app.scrapers.khmelnytskoblenergo.constants import (
    POST_SELECTOR,
    UPDATED_PATTERN,
    VERSION_START,
)
from app.utils.text import text_of


def parse_post(html: str, current: datetime) -> DayPost | None:
    """Графік доби з усіма версіями допису; None, якщо черг немає."""
    tree = LexborHTMLParser(html)
    heading, body = tree.css_first("h1"), tree.css_first(POST_SELECTOR)
    if heading is None or body is None:
        raise ParseError("post layout changed: no heading or text")
    title = text_of(heading)

    versions: list[DayPost] = []
    anchor = current
    for number, segment in enumerate(split_versions(text_of(body))):
        stamped = f"{title} {segment}" if number == 0 else segment
        post = day_post(title, segment, read_updated_at(stamped, anchor), current)
        if post is None:
            if number == 0:
                return None
            continue
        headline = f"{title} {post.intro}" if number == 0 else post.intro
        post = post.model_copy(update={"update": bool(UPDATE_PATTERN.search(headline))})
        if remainder_slot(post) is None:
            post = post.model_copy(update={"queues": with_quiet_queues(post.queues)})
        versions.append(post)
        anchor = post.updated_at
    return versions[0].model_copy(update={"earlier": tuple(versions[1:])})


def split_versions(text: str) -> list[str]:
    """Допис накопичує версії графіка, найновіша зверху."""
    starts = [match.start() for match in VERSION_START.finditer(text)]
    if len(starts) < 2:
        return [text]
    bounds = [0, *starts[1:], len(text)]
    return [text[a:b] for a, b in pairwise(bounds)]


def read_updated_at(text: str, current: datetime) -> datetime:
    """Час оновлення, який називає допис (з датою, коли вона є), інакше `current`:
    без дати це найпізніший такий час доби не після `current`.
    """
    matches = list(UPDATED_PATTERN.finditer(text))
    if not matches:
        return current
    found = next((match for match in matches if match.group(3)), matches[0])
    hour, minute, day = int(found.group(1)), int(found.group(2)), found.group(3)
    if day:
        return parse_datetime(f"{day} {hour}:{minute:02d}", DATE_TIME_FORMAT)
    return stamp_from_time(hour, minute, current)
