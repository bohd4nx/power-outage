import asyncio
import logging
from collections import Counter
from collections.abc import Sequence
from datetime import date

from app.regions import Region
from app.scrapers.exceptions import ParseError, ScrapeError
from app.scrapers.runner.constants import MAX_CONCURRENCY, REGION_TIMEOUT
from app.scrapers.runner.enums import Outcome
from app.scrapers.runner.schemas import CycleResult, Provider, RegionReport, Sink
from app.scrapers.schemas import ScrapeResult

logger = logging.getLogger(__name__)


def failure_text(exc: Exception) -> str:
    """Текст помилки, що зберігається в стані джерела й іде в лог."""
    if isinstance(exc, TimeoutError):
        return f"TimeoutError: no result in {REGION_TIMEOUT}s"
    return f"{type(exc).__name__}: {exc}"


def outcome_of(changed: bool | None) -> Outcome:
    if changed is None:
        return Outcome.EMPTY
    return Outcome.STORED if changed else Outcome.UNCHANGED


async def scrape_region(
    provider: Provider,
    region: Region,
    sink: Sink,
    semaphore: asyncio.Semaphore,
) -> RegionReport:
    """Ніколи не піднімає винятків: область, що не вдалася, зберігає останній збережений
    знімок як поточний.
    """
    name = f"{provider.source}/{region.value}"
    async with semaphore:
        try:
            async with asyncio.timeout(REGION_TIMEOUT):
                result = await provider.scrape(region)
                changed = await sink.store(provider.source, region, result)
        except ParseError as exc:
            # Дані є, але їхня форма змінилася: парсеру потрібна людина.
            error = failure_text(exc)
            logger.error("%s: %s", name, error)
        except (TimeoutError, ScrapeError) as exc:
            error = failure_text(exc)
            logger.warning("%s: %s", name, error)
        except Exception as exc:
            error = failure_text(exc)
            logger.exception("%s: unexpected failure", name)
        else:
            outcome = outcome_of(changed)
            logger.debug("%s: %s", name, outcome.value)
            return RegionReport(
                source=provider.source,
                region=region,
                outcome=outcome,
                published=published_days(result),
            )
        await record_failure(sink, provider.source, region, name, error)
    return RegionReport(source=provider.source, region=region, outcome=Outcome.FAILED)


async def record_failure(
    sink: Sink, source: str, region: Region, name: str, error: str
) -> None:
    """Ніколи не піднімає винятків: збій запису стану лише логується."""
    try:
        await sink.fail(source, region, error)
    except Exception:
        logger.exception("%s: could not record the scrape status", name)


def published_days(result: ScrapeResult) -> frozenset[date]:
    if result.schedule is None:
        return frozenset()
    return frozenset(
        day
        for day, queues in result.schedule.days.items()
        if any(set(slots) - {"0"} for slots in queues.values())
    )


async def scrape_all(providers: Sequence[Provider], sink: Sink) -> CycleResult:
    """Збирає всі регіони паралельно; збій одного не зупиняє решту."""
    semaphore = asyncio.Semaphore(MAX_CONCURRENCY)
    reports = await asyncio.gather(
        *(
            scrape_region(provider, region, sink, semaphore)
            for provider in providers
            for region in provider.regions
        )
    )
    counts = Counter(report.outcome for report in reports)
    return CycleResult(
        stored=counts[Outcome.STORED],
        unchanged=counts[Outcome.UNCHANGED],
        empty=counts[Outcome.EMPTY],
        failed=counts[Outcome.FAILED],
        reports=tuple(reports),
    )
