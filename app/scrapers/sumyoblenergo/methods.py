import json
import re
from collections.abc import Iterable
from datetime import date, timedelta
from itertools import pairwise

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
    BOX_PROBE,
    BOX_STEP,
    CATEGORY,
    DASH_AREA,
    DASH_HEIGHT,
    DASH_LEVEL,
    DASH_WIDTH,
    DIGIT_PLACES,
    FIRST_BOX_X,
    FLIGHT_PATTERN,
    GLYPH_SIZE,
    GLYPHS_PER_LINE,
    GRID_GAP,
    GRID_LEVEL,
    GRID_LINES,
    GRID_TOP,
    GRID_XS,
    IMAGE_PATTERN,
    INK_LEVEL,
    MAX_DIFFERENCE,
    MIN_MARGIN,
    NARROW_WIDTH,
    PAPER_LEVEL,
    ROW_HEIGHTS,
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
    width = image.width
    wide = width >= BASE_WIDTH and (width - BASE_WIDTH) % BOX_STEP == 0
    if width != NARROW_WIDTH and not wide:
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


def row_bounds(image: Image.Image) -> list[tuple[int, int]]:
    """Верх і низ кожного з дванадцяти рядків за лініями сітки."""
    lines: list[tuple[int, int]] = []
    for y in range(GRID_TOP, image.height):
        if any(min(rgb_at(image, x, y)) < GRID_LEVEL for x in GRID_XS):
            continue
        if lines and y - lines[-1][1] <= GRID_GAP:
            lines[-1] = (lines[-1][0], y)
        else:
            lines.append((y, y))
    if len(lines) < GRID_LINES:
        raise ParseError(f"expected {GRID_LINES} grid lines, found {len(lines)}")
    rows = [(upper[1] + 1, lower[0]) for upper, lower in pairwise(lines[1:GRID_LINES])]
    lowest, highest = ROW_HEIGHTS
    if not all(lowest <= bottom - top <= highest for top, bottom in rows):
        raise ParseError(f"unexpected table rows {rows}")
    return rows


def box_top(image: Image.Image, top: int, bottom: int) -> int | None:
    """Верх першої комірки рядка; None — комірки відомого кольору в ньому немає."""
    x = FIRST_BOX_X + BOX_PROBE
    return next(
        (y for y in range(top, bottom) if rgb_at(image, x, y) in BOX_COLORS), None
    )


def has_dash(image: Image.Image, top: int) -> bool:
    left, upper, right, lower = DASH_AREA
    area = image.crop(
        (FIRST_BOX_X + left, top + upper, FIRST_BOX_X + right, top + lower)
    )
    box = area.getchannel("R").point(lambda level: 255 * (level > DASH_LEVEL)).getbbox()
    if box is None:
        return False
    narrowest, widest = DASH_WIDTH
    return narrowest <= box[2] - box[0] <= widest and box[3] - box[1] <= DASH_HEIGHT


def read_table(png: bytes) -> dict[str, str]:
    """Черга -> 48 слотів. Прочерк — доба без відключень; рядок без комірок і без
    прочерку лишається невідомим, бо так виглядала б і нова розмальовка.
    """
    image = open_table(png)
    queues = {}
    for row, (queue, (top, bottom)) in enumerate(
        zip(QUEUES, row_bounds(image), strict=True)
    ):
        y = box_top(image, top, bottom)
        if y is None:
            quiet = has_dash(image, top)
            queues[queue] = outages_to_slots([]) if quiet else UNKNOWN_DAY
            continue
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
