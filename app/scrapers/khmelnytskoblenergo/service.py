from functools import partial

from app.regions import Region
from app.scrapers import PostSite, linked_posts
from app.scrapers.khmelnytskoblenergo.constants import (
    INDEX_MARKER,
    POST_LINK_PATTERN,
    POST_MARKER,
    SOURCE,
    URL,
)
from app.scrapers.khmelnytskoblenergo.methods import parse_post

SITE = PostSite(
    source=SOURCE,
    region=Region.KHMELNYTSKYI,
    url=URL,
    index_marker=INDEX_MARKER,
    post_marker=POST_MARKER,
    find=partial(linked_posts, POST_LINK_PATTERN),
    parse=parse_post,
)
