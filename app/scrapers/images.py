"""Спільне для графіків, які оператори публікують картинкою."""

from collections.abc import Iterable
from io import BytesIO
from itertools import groupby
from pathlib import Path
from typing import cast

from PIL import Image, UnidentifiedImageError

from app.scrapers.exceptions import ParseError


def open_image(
    data: bytes, expected_size: tuple[int, int] | None = None
) -> Image.Image:
    try:
        image = Image.open(BytesIO(data)).convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise ParseError(f"unreadable graph image: {error}") from error
    if expected_size is not None and image.size != expected_size:
        raise ParseError(f"graph image is {image.size}, expected {expected_size}")
    return image


def rgb_at(image: Image.Image, x: int, y: int) -> tuple[int, ...]:
    """Піксель картинки в режимі RGB (так її віддає `open_image`)."""
    return cast("tuple[int, ...]", image.getpixel((x, y)))


def digit_sheet(
    path: Path, size: tuple[int, int]
) -> tuple[tuple[Image.Image, ...], ...]:
    """Зразки кожної цифри з файла: стовпчики — цифри 0-9, рядки — варіанти."""
    sheet = Image.open(path).convert("L")
    width, height = size
    return tuple(
        tuple(
            sheet.crop((digit * width, top, (digit + 1) * width, top + height))
            for top in range(0, sheet.height, height)
        )
        for digit in range(10)
    )


def pick_digit(
    scores: Iterable[tuple[float, str]], max_difference: float, min_margin: float
) -> str:
    """Цифра з найменшою різницею. Задалека від зразків чи надто близька до другої —
    `ParseError`: неправильна цифра гірша за жодну.
    """
    (best, digit), (second, _) = sorted(scores)[:2]
    if best > max_difference or second - best < min_margin:
        raise ParseError("unrecognised digit in the graph image")
    return digit


def ink_mask(grey: Image.Image, level: int) -> Image.Image:
    """Темніше за `level` — чорнило (255), решта — тло (0)."""
    return grey.point(lambda value: 255 if value < level else 0)


def inked_spans(mask: Image.Image, axis: int) -> list[tuple[int, int]]:
    """Проміжки `[початок, кінець)` з чорнилом уздовж осі: 0 — стовпчики, 1 — рядки."""
    width, height = mask.size
    boxes = (
        (i, 0, i + 1, height) if axis == 0 else (0, i, width, i + 1)
        for i in range(mask.size[axis])
    )
    inked = (mask.crop(box).getbbox() is not None for box in boxes)
    spans = []
    for filled, run in groupby(enumerate(inked), key=lambda item: item[1]):
        if filled:
            places = [place for place, _ in run]
            spans.append((places[0], places[-1] + 1))
    return spans
