from datetime import date, timedelta
from io import BytesIO
from typing import cast

from PIL import Image, UnidentifiedImageError

from app.regions import Region
from app.schedules import QUEUES, RegionSchedule
from app.scrapers import ParseError, make_schedule, parse_json
from app.scrapers.volynoblenergo.constants import (
    COLOR_TOLERANCE,
    COLUMN_STEP,
    COLUMNS,
    DARK,
    FIRST_COLUMN_X,
    FIRST_ROW_Y,
    IMAGE_SIZE,
    LIGHT,
    ROW_STEP,
)
from app.scrapers.volynoblenergo.schemas import GRAPHS_ADAPTER, Graph
from app.utils.dates import TIMEZONE


def latest_graphs(graphs_json: str, current: date) -> dict[date, Graph]:
    found: dict[date, Graph] = {}
    for graph in parse_json(GRAPHS_ADAPTER, graphs_json, "graph archive"):
        if not current <= graph.day <= current + timedelta(days=1):
            continue
        if graph.day not in found or (
            graph.image.uploaded_at > found[graph.day].image.uploaded_at
        ):
            found[graph.day] = graph
    return found


def color_distance(pixel: tuple[int, ...], color: tuple[int, int, int]) -> int:
    return max(
        abs(channel - target) for channel, target in zip(pixel, color, strict=False)
    )


def open_image(png: bytes) -> Image.Image:
    try:
        image = Image.open(BytesIO(png)).convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise ParseError(f"unreadable graph image: {error}") from error
    if image.size != IMAGE_SIZE:
        raise ParseError(f"graph image is {image.size}, expected {IMAGE_SIZE}")
    return image


def cell_slot(image: Image.Image, x: int, y: int) -> str:
    pixel = cast("tuple[int, ...]", image.getpixel((x, y)))
    if color_distance(pixel, DARK) <= COLOR_TOLERANCE:
        return "2"
    if color_distance(pixel, LIGHT) <= COLOR_TOLERANCE:
        return "1"
    raise ParseError(f"unexpected cell color {pixel}: layout changed")


def read_image(png: bytes) -> dict[str, str]:
    """Черга -> 48 слотів із зображення графіка; інший розмір чи колір клітинки, що не
    є ні світлим, ні темним, — це зміна макета, а не привід вгадувати.
    """
    image = open_image(png)
    return {
        queue: "".join(
            cell_slot(
                image, FIRST_COLUMN_X + COLUMN_STEP * column, top + ROW_STEP * row
            )
            for top in FIRST_ROW_Y
            for column in range(COLUMNS)
        )
        for row, queue in enumerate(QUEUES)
    }


def build_schedule(
    images: dict[date, tuple[bytes, Graph]], region: Region
) -> RegionSchedule | None:
    if not images:
        return None
    return make_schedule(
        region=region,
        updated_at=max(
            graph.image.uploaded_at for _, graph in images.values()
        ).astimezone(TIMEZONE),
        days={day: read_image(png) for day, (png, _) in images.items()},
    )
