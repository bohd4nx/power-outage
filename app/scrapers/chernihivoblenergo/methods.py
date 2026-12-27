from datetime import date
from typing import cast

from PIL import Image, ImageChops, ImageStat

from app.schedules import QUEUES, UNKNOWN_DAY
from app.scrapers import (
    ParseError,
    digit_sheet,
    ink_mask,
    inked_spans,
    open_image,
    outages_to_slots,
    pick_digit,
)
from app.scrapers.chernihivoblenergo.constants import (
    ASPECT_TOLERANCE,
    CARD_COLOR,
    CARD_MIN_HEIGHT,
    CARD_TOLERANCE,
    CARDS_TOP,
    COLUMNS_X,
    DATE_BOX,
    DATE_DIGIT_HEIGHT,
    DATE_DIGITS,
    DATE_INK_LEVEL,
    DIGIT_PLACES,
    GLYPH_SIZE,
    GLYPHS_PER_LINE,
    IMAGE_SIZE,
    INK_LEVEL,
    LABEL_MIN_HEIGHT,
    LABEL_OUTLINE,
    MAX_DIFFERENCE,
    MIN_LINE_HEIGHT,
    MIN_LINE_WIDTH,
    MIN_MARGIN,
    QUIET_LEFT,
    QUIET_MAX_DIFFERENCE,
    QUIET_PATH,
    QUIET_SIZE_TOLERANCE,
    ROWS,
    SHIFTS,
    TEMPLATES_PATH,
    TEXT_BOTTOM,
    TEXT_LEFT,
    TEXT_RIGHT,
    WHITE_LEVEL,
)


def open_graph(jpeg: bytes) -> Image.Image:
    image = open_image(jpeg)
    width, height = IMAGE_SIZE
    if abs(image.width / image.height - width / height) > ASPECT_TOLERANCE:
        raise ParseError(f"graph image is {image.size}: another layout")
    if image.size == IMAGE_SIZE:
        return image
    return image.resize(IMAGE_SIZE, Image.Resampling.LANCZOS)


def normalized(glyph: Image.Image) -> Image.Image:
    """Цифра, обрізана по чорнилу, розтягнута за яскравістю й зведена до зразків."""
    box = ink_mask(glyph, INK_LEVEL).getbbox()
    if box is None:
        raise ParseError("an empty glyph")
    cut = glyph.crop(box)
    low, high = cast("tuple[int, int]", cut.getextrema())
    stretched = cut.point(lambda level: (level - low) * 255 // max(1, high - low))
    return stretched.resize(GLYPH_SIZE, Image.Resampling.BICUBIC)


def difference(cell: Image.Image, template: Image.Image) -> float:
    """Середня різниця за найкращого зсуву в межах пікселя."""
    return min(
        ImageStat.Stat(
            ImageChops.difference(cell, ImageChops.offset(template, dx, dy))
        ).mean[0]
        for dx in SHIFTS
        for dy in SHIFTS
    )


def read_digit(glyph: Image.Image) -> str:
    cell = normalized(glyph)
    scores = (
        (min(difference(cell, template) for template in found), str(digit))
        for digit, found in enumerate(digit_sheet(TEMPLATES_PATH, GLYPH_SIZE))
    )
    return pick_digit(scores, MAX_DIFFERENCE, MIN_MARGIN)


def glyphs(line: Image.Image, level: int = INK_LEVEL) -> list[Image.Image]:
    return [
        line.crop((left, 0, right, line.height))
        for left, right in inked_spans(ink_mask(line, level), 0)
    ]


def read_day(image: Image.Image) -> date:
    """Читає дату із заголовка картинки; без восьми цифр кидає `ParseError`."""
    line = image.crop(DATE_BOX).getchannel("R")
    tall = []
    for glyph in glyphs(line, DATE_INK_LEVEL):
        box = ink_mask(glyph, DATE_INK_LEVEL).getbbox()
        if box is not None and box[3] - box[1] >= DATE_DIGIT_HEIGHT:
            tall.append(glyph)
    if len(tall) != DATE_DIGITS:
        raise ParseError(f"no date in the graph image: {len(tall)} digits")
    text = "".join(read_digit(glyph) for glyph in tall)
    try:
        return date(int(text[4:]), int(text[2:4]), int(text[:2]))
    except ValueError as error:
        raise ParseError(f"no such day in the image: {text}") from error


def card_mask(column: Image.Image) -> Image.Image:
    """255 там, де колір не далі за допуск від заливки картки."""
    delta = ImageChops.difference(column, Image.new("RGB", column.size, CARD_COLOR))
    red, green, blue = delta.split()
    worst = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    return worst.point(lambda level: 255 if level <= CARD_TOLERANCE else 0)


def card_edges(image: Image.Image, left: int) -> list[tuple[int, int]]:
    """Верх і низ карток стовпчика, знайдені за заливкою біля лівого краю."""
    for x in range(left - 10, left + 30):
        mask = card_mask(image.crop((x, CARDS_TOP, x + 1, image.height)))
        cards = [
            (CARDS_TOP + top, CARDS_TOP + bottom)
            for top, bottom in inked_spans(mask, 1)
            if bottom - top > CARD_MIN_HEIGHT
        ]
        if len(cards) == ROWS:
            return cards
    raise ParseError("queue cards not found: layout changed")


def read_interval(line: Image.Image) -> tuple[str, str]:
    found = glyphs(line)[-GLYPHS_PER_LINE:]
    if len(found) != GLYPHS_PER_LINE:
        raise ParseError(f"expected HH:MM - HH:MM, got {len(found)} glyphs")
    digits = "".join(read_digit(found[place]) for place in DIGIT_PLACES)
    return f"{digits[:2]}:{digits[2:4]}", f"{digits[4:6]}:{digits[6:]}"


def card_text(
    image: Image.Image,
    left: int,
    right: int,
    top: int,
    bottom: int,
    indent: int = TEXT_LEFT,
) -> Image.Image:
    """Усе під білою назвою черги; типовий відступ відтинає значки ліворуч."""
    card = image.crop((left + indent, top, right - TEXT_RIGHT, bottom - TEXT_BOTTOM))
    white = card.getchannel("B").point(lambda level: 255 if level > WHITE_LEVEL else 0)
    for top_row, bottom_row in inked_spans(white, 1):
        if bottom_row - top_row >= LABEL_MIN_HEIGHT:
            below = bottom_row + LABEL_OUTLINE
            return card.crop((0, below, card.width, card.height)).convert("L")
    raise ParseError("queue name not found on a card: layout changed")


def read_card(text: Image.Image) -> str:
    """Читає відключення з картки черги; порожня картка — невідомий день."""
    outages: list[tuple[str, str]] = []
    for start, end in inked_spans(ink_mask(text, INK_LEVEL), 1):
        line = text.crop((0, start, text.width, end))
        box = ink_mask(line, INK_LEVEL).getbbox()
        if box is None or box[2] - box[0] < MIN_LINE_WIDTH:
            continue
        if end - start < MIN_LINE_HEIGHT:
            raise ParseError("a cut line on a card: layout changed")
        outages.append(read_interval(line))
    # «00:00» як кінець — кінець доби.
    edges = [
        edge
        for begin, end in outages
        for edge in (begin, end if end != "00:00" else "24:00")
    ]
    if edges != sorted(edges):
        raise ParseError(f"intervals out of order on a card: {outages}")
    return outages_to_slots(outages) if outages else UNKNOWN_DAY


def is_quiet(text: Image.Image) -> bool:
    """Чи є на картці напис, що відключень не прогнозується."""
    box = ink_mask(text, INK_LEVEL).getbbox()
    if box is None:
        return False
    sample = Image.open(QUIET_PATH).convert("L")
    found = text.crop(box)
    if any(
        abs(side - expected) > QUIET_SIZE_TOLERANCE
        for side, expected in zip(found.size, sample.size, strict=True)
    ):
        return False
    delta = ImageChops.difference(found.resize(sample.size), sample)
    return ImageStat.Stat(delta).mean[0] <= QUIET_MAX_DIFFERENCE


def read_queue(
    image: Image.Image, left: int, right: int, edges: tuple[int, int]
) -> str:
    if is_quiet(card_text(image, left, right, *edges, QUIET_LEFT)):
        return outages_to_slots([])
    return read_card(card_text(image, left, right, *edges))


def read_graph(jpeg: bytes) -> tuple[date, dict[str, str]]:
    """Доба та черга -> 48 слотів. Картка без проміжків лишається невідомою."""
    image = open_graph(jpeg)
    day = read_day(image)
    columns = [card_edges(image, left) for left, _ in COLUMNS_X]
    slots = [
        read_queue(image, left, right, columns[column][row])
        for row in range(ROWS)
        for column, (left, right) in enumerate(COLUMNS_X)
    ]
    if all(queue == UNKNOWN_DAY for queue in slots):
        raise ParseError("no intervals on any card: layout changed")
    return day, dict(zip(QUEUES, slots, strict=True))
