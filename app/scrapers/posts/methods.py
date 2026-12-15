import re
from collections.abc import Iterable, Sequence
from datetime import date, datetime

from app.notices import build_notice
from app.regions import Region
from app.schedules import ON_DAY, SLOT_MINUTES, UNKNOWN_DAY
from app.scrapers.constants import QUEUE_INTERVALS_PATTERN
from app.scrapers.exceptions import ParseError
from app.scrapers.methods import make_schedule, queue_slots
from app.scrapers.posts.constants import HOURS_LABEL
from app.scrapers.posts.schemas import DayPost
from app.scrapers.schemas import ScrapeResult
from app.utils.dates import TIMEZONE, find_day, today_and_tomorrow
from app.utils.text import clean


def intro_text(text: str) -> str:
    """Те, що допис каже перед списками черг: оголошення."""
    match = QUEUE_INTERVALS_PATTERN.search(text)
    head = text[: match.start()] if match else text
    return clean(HOURS_LABEL.split(head)[0])


def linked_posts(pattern: re.Pattern[str], index: str, current: datetime) -> list[str]:
    """`pattern` захоплює адресу й номер дня, бо адреси не містять місяця."""
    wanted = {day.day for day in today_and_tomorrow(current.date())}
    found = {path: None for path, day in pattern.findall(index) if int(day) in wanted}
    return list(found)


def day_post(
    heading: str,
    body: str,
    updated_at: datetime,
    current: datetime,
    update_pattern: re.Pattern[str] | None = None,
) -> DayPost | None:
    """None, коли допис не містить черг; `update_pattern` у заголовку чи вступі позначає
    оновлення."""
    queues = queue_slots(body)
    if not queues:
        return None
    day = find_day(heading, current.date())
    if day is None:
        raise ParseError(f"no day in the heading {heading!r}")
    intro = intro_text(body)
    return DayPost(
        day=day,
        updated_at=updated_at,
        queues=queues,
        intro=intro,
        update=bool(update_pattern and update_pattern.search(f"{heading} {intro}")),
    )


def current_posts(
    posts: Iterable[DayPost | None], current: datetime
) -> list[DayPost | None]:
    """Допис іншого місяця з тим самим числом розкриває день у його заголовку."""
    wanted = today_and_tomorrow(current.date())
    return [post for post in posts if post is None or post.day in wanted]


def remainder_slot(post: DayPost) -> int | None:
    """Слот, з якого допис перелічує відключення, коли це оновлення тієї ж доби, на яку
    воно видане: такі дописи містять лише залишок доби. Оновлення, видане наперед,
    — повний список.
    """
    moment = post.updated_at.astimezone(TIMEZONE)
    if not post.update or moment.date() != post.day:
        return None
    return (moment.hour * 60 + moment.minute) // SLOT_MINUTES


def splice(older: DayPost | None, post: DayPost) -> DayPost:
    """Слоти до моменту оновлення беруться зі старішого допису, далі з оновлення; черги,
    яких немає в оновленні, далі без відключень."""
    cut = remainder_slot(post)
    if cut is None:
        return post
    before = older.queues if older else {}
    queues = {
        queue: before.get(queue, UNKNOWN_DAY)[:cut]
        + post.queues.get(queue, ON_DAY)[cut:]
        for queue in sorted(before.keys() | post.queues.keys())
    }
    return post.model_copy(update={"queues": queues})


def merge_day(posts: Sequence[DayPost]) -> DayPost:
    # Сайти перелічують новіше першим, тож за однакового часу виграє той, що раніше в
    # переліку: `reverse=True` зберігає порядок рівних.
    newest_first = sorted(posts, key=lambda post: post.updated_at, reverse=True)
    versions = [
        version
        for post in reversed(newest_first)
        for version in (*reversed(post.earlier), post)
    ]
    merged = splice(None, versions[0])
    for version in versions[1:]:
        merged = splice(merged, version)
    return merged.model_copy(update={"earlier": ()})


def merge_days(posts: Sequence[DayPost]) -> dict[date, DayPost]:
    by_day: dict[date, list[DayPost]] = {}
    for post in posts:
        by_day.setdefault(post.day, []).append(post)
    return {day: merge_day(group) for day, group in by_day.items()}


def schedule_from_posts(
    region: Region, posts: Sequence[DayPost | None], current: date
) -> ScrapeResult:
    """Усе, що знайдено за один візит: графік кожної доби складається з її дописів
    (оновлення, що перелічує залишок доби, доповнює попередній), найновіший допис
    загалом — оголошення. Жодного допису — успішна перевірка джерела, що нічого не
    публікує; дописи, жоден із яких не має графіка, — зміна розмітки.
    """
    found = [post for post in posts if post is not None]
    if posts and not found:
        raise ParseError("posts found but none lists queues: layout changed")
    if not found:
        return ScrapeResult()

    days = merge_days(found)
    latest = max(days.values(), key=lambda post: post.updated_at)
    schedule = make_schedule(
        region,
        latest.updated_at,
        {day: post.queues for day, post in days.items()},
    )
    return ScrapeResult(
        schedule=schedule, notice=build_notice(region, latest.intro, current)
    )
