import asyncio
import logging
import signal
import time
from collections.abc import Awaitable, Callable, Sequence
from contextlib import suppress
from datetime import datetime
from functools import partial

from app.core import settings, setup_logging
from app.database import engine
from app.regions import Region
from app.scrapers import (
    UNSCRAPED,
    CycleResult,
    DatabaseSink,
    PostsService,
    Provider,
    ScrapeClient,
    Sink,
    scrape_all,
)
from app.scrapers.cherkasyoblenergo import CherkasyService
from app.scrapers.chernivtsioblenergo import ChernivtsiService
from app.scrapers.dtek import DtekService
from app.scrapers.ivanofrankivskoblenergo import IvanoFrankivskService
from app.scrapers.kharkivoblenergo import KharkivService
from app.scrapers.khmelnytskoblenergo import SITE as KHMELNYTSKYI
from app.scrapers.kirovohradoblenergo import KirovohradService
from app.scrapers.lvivoblenergo import LvivService
from app.scrapers.mykolaivoblenergo import MykolaivService
from app.scrapers.oeoutagedata import MIRRORS, MirrorService
from app.scrapers.poltavaoblenergo import PoltavaService
from app.scrapers.rivneoblenergo import RivneService
from app.scrapers.sumyoblenergo import SumyService
from app.scrapers.ternopiloblenerho import warn_if_published
from app.scrapers.vinnytsiaoblenergo import VinnytsiaService
from app.scrapers.volynoblenergo import VolynService
from app.scrapers.yasno import OPERATORS as YASNO_OPERATORS
from app.scrapers.yasno import YasnoService
from app.scrapers.zaporizhzhiaoblenergo import ZaporizhzhiaService
from app.scrapers.zhytomyroblenergo import ZhytomyrService
from app.utils.dates import next_cycle_delay, now, today_and_tomorrow

# __name__ дорівнює "__main__", коли запуск іде через `python -m app.worker`.
logger = logging.getLogger("app.worker")


async def run_probes(probes: Sequence[Callable[[], Awaitable[None]]]) -> None:
    for probe in probes:
        try:
            await probe()
        except Exception:
            logger.exception("source probe failed")


async def prune_snapshots(sink: Sink) -> None:
    try:
        removed = await sink.prune()
    except Exception:
        logger.exception("could not prune old snapshots")
    else:
        if removed:
            logger.info("pruned %s old snapshots", removed)


async def run(
    providers: Sequence[Provider],
    sink: Sink,
    probes: Sequence[Callable[[], Awaitable[None]]] = (),
) -> None:
    """Збирає області до скасування; `probes` лише пишуть у лог."""
    regions = sorted(
        {region for provider in providers for region in provider.regions},
        key=str,
    )
    logger.info(
        "started with %s regions from %s sources, every %ss, "
        "not scraped (no source): %s",
        len(regions),
        len(providers),
        settings.SCRAPE_INTERVAL_SECONDS,
        ", ".join(sorted(UNSCRAPED)),
    )
    while True:
        started_at = now()
        started = time.monotonic()
        result = await scrape_all(providers, sink)
        log_cycle(result, regions, started_at, time.monotonic() - started)
        await run_probes(probes)
        await prune_snapshots(sink)
        await asyncio.sleep(
            next_cycle_delay(settings.SCRAPE_INTERVAL_SECONDS, started_at, now())
        )


def log_cycle(
    result: CycleResult,
    regions: Sequence[Region],
    started_at: datetime,
    elapsed: float,
) -> None:
    """Підсумок циклу за областями з джерелом; ті, чого бракує, названо окремо."""
    today, tomorrow = today_and_tomorrow(started_at.date())
    total = len(regions)
    has_today = result.published_on(today)
    has_tomorrow = result.published_on(tomorrow)
    logger.info(
        "cycle in %.1fs, scraped %s/%s, today %s/%s, tomorrow %s/%s, "
        "failing %s, changed %s",
        elapsed,
        len(result.scraped),
        total,
        len(has_today),
        total,
        len(has_tomorrow),
        total,
        len(result.failing),
        result.stored,
    )
    everywhere = frozenset(regions)
    gaps = (
        (logging.WARNING, "failing", result.failing),
        (logging.INFO, "no hours for today", everywhere - has_today),
        (logging.INFO, "no hours for tomorrow", everywhere - has_tomorrow),
    )
    for level, name, missing in gaps:
        if missing:
            logger.log(level, "%s: %s", name, ", ".join(sorted(missing)))


def build_providers(http: ScrapeClient) -> list[Provider]:
    return [
        CherkasyService(http),
        ChernivtsiService(http),
        DtekService(http),
        IvanoFrankivskService(http),
        KharkivService(http),
        PostsService(http, KHMELNYTSKYI),
        KirovohradService(http),
        LvivService(http),
        MykolaivService(http),
        PoltavaService(http),
        RivneService(http),
        SumyService(http),
        VinnytsiaService(http),
        VolynService(http),
        *(YasnoService(http, source) for source in YASNO_OPERATORS),
        ZaporizhzhiaService(http),
        ZhytomyrService(http),
        *(MirrorService(http, source) for source in MIRRORS),
    ]


async def main() -> None:
    """Працює до SIGINT/SIGTERM: обірваний цикл відкладає свої області до наступного."""
    setup_logging()
    loop = asyncio.get_running_loop()
    try:
        async with ScrapeClient() as http:
            worker = asyncio.create_task(
                run(
                    build_providers(http),
                    DatabaseSink(),
                    (partial(warn_if_published, http),),
                )
            )
            for signum in (signal.SIGINT, signal.SIGTERM):
                loop.add_signal_handler(signum, worker.cancel)
            with suppress(asyncio.CancelledError):
                await worker
    finally:
        await engine.dispose()
    logger.info("stopped")


if __name__ == "__main__":
    asyncio.run(main())
