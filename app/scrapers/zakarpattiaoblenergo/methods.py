from datetime import date, datetime, timedelta

from PIL import Image, ImageChops, ImageOps, ImageStat

from app.schedules import QUEUES
from app.scrapers import (
    ParseError,
    ink_mask,
    inked_spans,
    open_image,
    parse_json,
    pick_digit,
    rgb_at,
)
from app.scrapers.zakarpattiaoblenergo.constants import (
    COLOR_TOLERANCE,
    DATE_BOTTOM,
    DATE_DIGITS_X,
    DATE_TOP,
    DIGIT_WIDTH,
    EDGE_LEVEL,
    FIRST_HOUR_X,
    HALF_OFFSETS,
    HEADER_LABEL,
    HOUR_WIDTH,
    IMAGE_SIZE,
    INK_LEVEL,
    LABEL_X,
    MAX_AHEAD_DAYS,
    MAX_DIFFERENCE,
    MIN_MARGIN,
    ON_COLOR,
    QUEUE_COLORS,
    ROW_CENTERS,
    SCALE,
)
from app.scrapers.zakarpattiaoblenergo.schemas import OPTIONS_ADAPTER, Option
from app.utils.dates import TIMEZONE

Templates = dict[str, list[Image.Image]]


def parse_options(text: str) -> list[Option]:
    """Картинки, які зараз показує сайт; `set_at` уже київський."""
    options = parse_json(OPTIONS_ADAPTER, text, "image options").members
    for option in options:
        option.set_at = option.set_at.replace(tzinfo=TIMEZONE)
    return [option for option in options if option.value]


def is_near(image: Image.Image, x: int, y: int, color: tuple[int, ...]) -> bool:
    pixel = rgb_at(image, x, y)
    return all(abs(a - b) <= COLOR_TOLERANCE for a, b in zip(pixel, color, strict=True))


def hour_x(hour: int) -> int:
    return FIRST_HOUR_X + round(hour * HOUR_WIDTH)


def cell_slot(image: Image.Image, x: int, y: int, color: tuple[int, ...]) -> str:
    if is_near(image, x, y, ON_COLOR):
        return "1"
    if is_near(image, x, y, color):
        return "2"
    raise ParseError(f"unexpected cell color {image.getpixel((x, y))}: layout changed")


def read_grid(image: Image.Image) -> dict[str, str]:
    queues = {}
    for row, (queue, y) in enumerate(zip(QUEUES, ROW_CENTERS, strict=True)):
        color = QUEUE_COLORS[row // 2]
        if not is_near(image, LABEL_X, y, color):
            raise ParseError(f"queue {queue} row has another color: layout changed")
        queues[queue] = "".join(
            cell_slot(image, hour_x(hour) + offset, y, color)
            for hour in range(24)
            for offset in HALF_OFFSETS
        )
    return queues


def trimmed(glyph: Image.Image) -> Image.Image:
    """Чорнило світлим на чорному, обрізане по краях цифри."""
    inverted = ImageOps.invert(glyph)
    box = inverted.point(lambda level: level if level > EDGE_LEVEL else 0).getbbox()
    if box is None:
        raise ParseError("no digit where the date should be")
    cut = inverted.crop(box)
    return cut.resize(
        (cut.width * SCALE, cut.height * SCALE), Image.Resampling.BILINEAR
    )


def difference(glyph: Image.Image, template: Image.Image) -> float:
    """Частка чорнила, що не збігається, за найкращого зсуву в межах пікселя."""
    size = (
        max(glyph.width, template.width) + 4 * SCALE,
        max(glyph.height, template.height) + 4 * SCALE,
    )
    base = Image.new("L", size)
    base.paste(glyph, (2 * SCALE, 2 * SCALE))
    ink = ImageStat.Stat(glyph).sum[0] + ImageStat.Stat(template).sum[0]
    best = 1.0
    for dx in range(SCALE, 3 * SCALE + 1):
        for dy in range(SCALE, 3 * SCALE + 1):
            other = Image.new("L", size)
            other.paste(template, (dx, dy))
            mismatch = ImageStat.Stat(ImageChops.difference(base, other)).sum[0]
            best = min(best, mismatch / ink)
    return best


def header_templates(grey: Image.Image) -> Templates:
    """Вирізає зразки цифр з годинних підписів самої картинки."""
    templates: Templates = {}
    left, top, right, bottom = HEADER_LABEL
    for hour in range(24):
        x = hour_x(hour)
        label = grey.crop((x + left, top, x + right, bottom)).rotate(-90, expand=True)
        spans = inked_spans(ink_mask(label, INK_LEVEL), 0)
        # «HH:00» — п'ять знаків; злиплі цифри дають менше, і такий підпис пропускаємо.
        if len(spans) != 5:
            continue
        for character, (start, end) in zip(f"{hour:02d}:00", spans, strict=True):
            if character != ":":
                glyph = label.crop((start, 0, end, label.height))
                templates.setdefault(character, []).append(trimmed(glyph))
    if len(templates) != 10:
        raise ParseError("header time labels do not show every digit")
    return templates


def read_digit(glyph: Image.Image, templates: Templates) -> str:
    scores = (
        (min(difference(glyph, template) for template in found), digit)
        for digit, found in templates.items()
    )
    return pick_digit(scores, MAX_DIFFERENCE, MIN_MARGIN)


def read_day(image: Image.Image, set_at: datetime) -> date:
    """Читає дату із заголовка; вона має бути не раніше завантаження."""
    grey = image.convert("L")
    templates = header_templates(grey)
    digits = "".join(
        read_digit(
            trimmed(grey.crop((x, DATE_TOP, x + DIGIT_WIDTH, DATE_BOTTOM))), templates
        )
        for x in DATE_DIGITS_X
    )
    try:
        day = date(int(digits[4:]), int(digits[2:4]), int(digits[:2]))
    except ValueError as error:
        raise ParseError(f"no such day in the image: {digits}") from error
    if not set_at.date() <= day <= set_at.date() + timedelta(days=MAX_AHEAD_DAYS):
        raise ParseError(f"image date {day} does not fit its upload at {set_at}")
    return day


def read_image(png: bytes, set_at: datetime) -> tuple[date, dict[str, str]]:
    image = open_image(png, IMAGE_SIZE)
    return read_day(image, set_at), read_grid(image)
