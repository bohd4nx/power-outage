import json
import re
from collections.abc import Iterable
from datetime import date, timedelta

from PIL import Image, ImageChops, ImageStat

from app.schedules import QUEUES, UNKNOWN_DAY
from app.scrapers import (
    ParseError,
    digit_sheet,
    ink_mask,
    inked_spans,
    open_image,
    outages_to_slots,
    parse_json,
    pick_digit,
    rgb_at,
)
from app.scrapers.sumyoblenergo.constants import (
    BASE_WIDTH,
    BOX_COLORS,
    BOX_STEP,
    CATEGORY,
    DIGIT_PLACES,
    FIRST_BOX_X,
    FLIGHT_PATTERN,
    GLYPH_SIZE,
    GLYPHS_PER_LINE,
    HEIGHT,
    IMAGE_PATTERN,
    INK_LEVEL,
    MAX_DIFFERENCE,
    MIN_MARGIN,
    PAPER_LEVEL,
    ROW_TOPS,
    TEMPLATES_PATH,
    TIME_LINE,
)
from app.scrapers.sumyoblenergo.schemas import NEWS_ADAPTER, Post


def flight_data(html: str) -> str:
    chunks = (json.loads(found) for found in FLIGHT_PATTERN.findall(html))
    return "".join(
        chunk[1] for chunk in chunks if len(chunk) > 1 and isinstance(chunk[1], str)
    )


def text_row(data: str, key: str) -> str:
    """Довгий текст Next.js виносить у рядок `key:T<довжина в байтах, hex>,<текст>`."""
    match = re.search(rf"(?<![0-9a-f]){re.escape(key)}:T([0-9a-f]+),", data)
    if match is None:
        raise ParseError(f"news text row {key!r} is missing")
    tail = data[match.end() :].encode()
    return tail[: int(match.group(1), 16)].decode(errors="ignore")


def parse_news(html: str) -> list[Post]:
    """Дописи про графіки; `content` — уже сам HTML, а не посилання на нього."""
    data = flight_data(html)
    start = data.find('"newsItems":')
    if start < 0:
        raise ParseError("news list not found")
    try:
        items, _ = json.JSONDecoder().raw_decode(data, start + len('"newsItems":'))
    except ValueError as error:
        raise ParseError(f"unreadable news list: {error}") from error
    posts = []
    for post in parse_json(NEWS_ADAPTER, json.dumps(items), "news list").posts:
        if all(category.name != CATEGORY for category in post.categories):
            continue
        if post.content.text.startswith("$"):
            post.content.text = text_row(data, post.content.text[1:])
        posts.append(post)
    return posts


def latest_posts(posts: Iterable[Post], current: date) -> dict[date, Post]:
    """Сьогодні й завтра; кожна зміна — новий допис, тож чинний той, що пізніший."""
    days = (current, current + timedelta(days=1))
    found: dict[date, Post] = {}
    for post in sorted(posts, key=lambda post: post.created_at):
        if post.day in days:
            found[post.day] = post
    return found


def image_path(post: Post) -> str | None:
    paths = set(IMAGE_PATTERN.findall(post.content.text))
    if len(paths) > 1:
        raise ParseError(f"several images in the post for {post.day}")
    return paths.pop() if paths else None


def open_table(png: bytes) -> Image.Image:
    image = open_image(png)
    width, height = image.size
    if height != HEIGHT or width < BASE_WIDTH or (width - BASE_WIDTH) % BOX_STEP:
        raise ParseError(f"unexpected table image size {image.size}")
    return image


def glyphs(line: Image.Image) -> list[Image.Image]:
    """Знаки рядка: їх розділяють стовпчики без чорнила."""
    ink = ink_mask(line, INK_LEVEL)
    box = ink.getbbox()
    if box is None:
        return []
    return [
        line.crop((left, box[1], right, box[3])) for left, right in inked_spans(ink, 0)
    ]


def read_digit(glyph: Image.Image) -> str:
    if glyph.width > GLYPH_SIZE[0] or glyph.height != GLYPH_SIZE[1]:
        raise ParseError(f"unexpected glyph size {glyph.size}")
    cell = Image.new("L", GLYPH_SIZE, 255)
    cell.paste(glyph.point(lambda level: 255 if level > PAPER_LEVEL else level), (0, 0))
    scores = (
        (ImageStat.Stat(ImageChops.difference(cell, template)).mean[0], str(digit))
        for digit, (template,) in enumerate(digit_sheet(TEMPLATES_PATH, GLYPH_SIZE))
    )
    return pick_digit(scores, MAX_DIFFERENCE, MIN_MARGIN)


def read_interval(image: Image.Image, x: int, y: int) -> tuple[str, str]:
    left, top, right, bottom = TIME_LINE
    found = glyphs(image.crop((x + left, y + top, x + right, y + bottom)).convert("L"))
    if len(found) != GLYPHS_PER_LINE:
        raise ParseError(f"expected HH:MM - HH:MM, got {len(found)} glyphs")
    digits = "".join(read_digit(found[place]) for place in DIGIT_PLACES)
    return f"{digits[:2]}:{digits[2:4]}", f"{digits[4:6]}:{digits[6:]}"


def box_color(image: Image.Image, x: int, y: int) -> tuple[int, ...] | None:
    color = rgb_at(image, x + 2, y + 10)
    return color if color in BOX_COLORS else None


def read_table(png: bytes) -> dict[str, str]:
    """Черга -> 48 слотів. Рядок без комірок лишається невідомим: зразка порожньої черги
    ще не було, а нова розмальовка комірок виглядала б так само.
    """
    image = open_table(png)
    queues = {}
    for row, (queue, y) in enumerate(zip(QUEUES, ROW_TOPS, strict=True)):
        outages = []
        for x in range(FIRST_BOX_X, image.width - BOX_STEP + 1, BOX_STEP):
            color = box_color(image, x, y)
            if color is None:
                break
            if color != BOX_COLORS[row % 2]:
                raise ParseError(f"queue {queue} has a box of the other row colour")
            outages.append(read_interval(image, x, y))
        queues[queue] = outages_to_slots(outages) if outages else UNKNOWN_DAY
    if all(slots == UNKNOWN_DAY for slots in queues.values()):
        raise ParseError("no outage boxes in the table: layout changed")
    return queues
