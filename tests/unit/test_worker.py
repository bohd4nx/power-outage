import asyncio
import signal
from collections import defaultdict
from types import TracebackType
from typing import NoReturn

import pytest

from app.core import settings
from app.regions import Region
from app.scrapers import UNSCRAPED, ParseError
from app.scrapers.oeoutagedata.constants import FILES
from app.sources import SOURCE_PRIORITY, source_rank
from app.worker import build_providers, main, run
from tests.support.http import FakeHttp
from tests.unit.scrapers.runner.fakes import FakeProvider, FakeSink


def sources_by_region() -> dict[Region, list[str]]:
    found: dict[Region, list[str]] = defaultdict(list)
    for provider in build_providers(FakeHttp()):
        for region in provider.regions:
            found[region].append(provider.source)
    return found


class TestBuildProviders:
    def test_every_provider_has_its_own_source(self) -> None:
        sources = [provider.source for provider in build_providers(FakeHttp())]

        assert len(sources) == len(set(sources))

    def test_every_region_with_a_provider_is_a_known_region(self) -> None:
        covered = {r for p in build_providers(FakeHttp()) for r in p.regions}

        assert covered <= set(Region)

    def test_the_regions_without_a_source_are_exactly_the_unscraped_ones(self) -> None:
        covered = {r for p in build_providers(FakeHttp()) for r in p.regions}

        assert set(Region) - covered == UNSCRAPED

    def test_only_known_regions_have_several_sources_and_all_are_ranked(
        self,
    ) -> None:
        shared = {
            region: found
            for region, found in sources_by_region().items()
            if len(found) > 1
        }

        assert set(shared) == {Region.KYIV, Region.DNIPROPETROVSK, Region.KHARKIV}
        assert all(set(found) <= set(SOURCE_PRIORITY) for found in shared.values())

    def test_the_mirror_backs_up_only_kharkiv_among_direct_providers(self) -> None:
        by_region = sources_by_region()

        overlaps = [
            region
            for region in FILES
            if any(source != "oeoutagedata" for source in by_region[region])
        ]

        assert overlaps == [Region.KHARKIV]
        assert source_rank("kharkivoblenergo") < source_rank("oeoutagedata")


class TestRun:
    @pytest.fixture(autouse=True)
    def one_cycle(self, monkeypatch: pytest.MonkeyPatch) -> None:
        async def stop(delay: float) -> NoReturn:
            self.waits.append(delay)
            raise asyncio.CancelledError

        self.waits: list[float] = []
        monkeypatch.setattr("app.worker.asyncio.sleep", stop)

    async def cycle(self, sink: FakeSink) -> None:
        provider = FakeProvider({Region.KYIV: None})

        with pytest.raises(asyncio.CancelledError):
            await run([provider], sink)

    async def test_scrapes_a_cycle_then_waits_for_the_next_one(self) -> None:
        sink = FakeSink(changed={Region.KYIV})

        await self.cycle(sink)

        assert [(source, region) for source, region, _ in sink.stored] == [
            ("fake", Region.KYIV)
        ]
        assert len(self.waits) == 1
        assert 0 <= self.waits[0] <= settings.SCRAPE_INTERVAL_SECONDS

    async def test_probes_run_after_each_cycle_and_a_failing_one_does_not_stop_it(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        calls: list[str] = []

        async def failing() -> None:
            calls.append("failing")
            raise RuntimeError("bug")

        async def fine() -> None:
            calls.append("fine")

        with pytest.raises(asyncio.CancelledError):
            await run([FakeProvider({Region.KYIV: None})], FakeSink(), (failing, fine))

        assert calls == ["failing", "fine"]
        assert "source probe failed" in caplog.messages

    async def test_old_snapshots_are_pruned_after_each_cycle(self) -> None:
        sink = FakeSink()

        await self.cycle(sink)

        assert sink.prunes == 1

    async def test_a_failing_prune_is_logged_and_the_worker_goes_on_waiting(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        sink = FakeSink(prune_error=ConnectionRefusedError("db"))

        with caplog.at_level("INFO", "app.worker"):
            await self.cycle(sink)

        assert len(self.waits) == 1
        assert [(r.levelname, r.getMessage()) for r in caplog.records][-1] == (
            "ERROR",
            "could not prune old snapshots",
        )
        assert "ConnectionRefusedError: db" in caplog.text

    async def test_the_cycle_line_counts_regions_not_checks(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level("INFO", "app.worker"):
            await self.cycle(FakeSink())

        (line,) = [m for m in caplog.messages if m.startswith("cycle in")]
        assert line.endswith(
            "scraped 1/1, today 1/1, tomorrow 0/1, failing 0, changed 0"
        )

    async def test_regions_without_hours_are_named_on_their_own_line(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level("INFO", "app.worker"):
            await self.cycle(FakeSink())

        assert "no hours for tomorrow: kyiv" in caplog.messages
        assert not [m for m in caplog.messages if m.startswith("failing:")]

    async def test_failing_regions_are_named_as_a_warning(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with (
            pytest.raises(asyncio.CancelledError),
            caplog.at_level("INFO", "app.worker"),
        ):
            await run([FakeProvider({Region.KYIV: ParseError("bad")})], FakeSink())

        gap = [r for r in caplog.records if r.getMessage().startswith("failing:")]
        assert [(r.levelname, r.getMessage()) for r in gap] == [
            ("WARNING", "failing: kyiv")
        ]

    async def test_the_start_line_names_the_regions_sources_and_the_skipped_ones(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level("INFO", "app.worker"):
            await self.cycle(FakeSink())

        (line,) = [m for m in caplog.messages if m.startswith("started")]
        assert line.startswith(
            f"started with 1 regions from 1 sources, every "
            f"{settings.SCRAPE_INTERVAL_SECONDS}s, not scraped (no source): "
        )
        assert "avtonomna-respublika-krym" in line

    async def test_removed_snapshots_are_reported(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        sink = FakeSink(removed=7)

        with caplog.at_level("INFO", "app.worker"):
            await self.cycle(sink)

        assert "pruned 7 old snapshots" in caplog.messages

    async def test_nothing_removed_is_not_reported(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level("INFO", "app.worker"):
            await self.cycle(FakeSink())

        assert not [m for m in caplog.messages if m.startswith("pruned")]


class FakeEngine:
    def __init__(self) -> None:
        self.disposed = 0

    async def dispose(self) -> None:
        self.disposed += 1


class FakeClient:
    closed = False

    async def __aenter__(self) -> FakeClient:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        FakeClient.closed = True


class TestMain:
    @pytest.fixture
    def engine(self, monkeypatch: pytest.MonkeyPatch) -> FakeEngine:
        engine = FakeEngine()
        FakeClient.closed = False
        monkeypatch.setattr("app.worker.setup_logging", lambda: None)
        monkeypatch.setattr("app.worker.ScrapeClient", FakeClient)
        monkeypatch.setattr("app.worker.build_providers", lambda http: [])
        monkeypatch.setattr("app.worker.DatabaseSink", lambda: FakeSink())
        monkeypatch.setattr("app.worker.engine", engine)
        return engine

    @pytest.mark.parametrize(
        "signum", [signal.SIGTERM, signal.SIGINT], ids=["sigterm", "sigint"]
    )
    async def test_a_signal_stops_the_worker_and_releases_resources(
        self,
        monkeypatch: pytest.MonkeyPatch,
        engine: FakeEngine,
        caplog: pytest.LogCaptureFixture,
        signum: signal.Signals,
    ) -> None:
        running = asyncio.Event()

        async def forever(providers: object, sink: object, probes: object) -> None:
            running.set()
            await asyncio.Event().wait()

        monkeypatch.setattr("app.worker.run", forever)
        task = asyncio.create_task(main())
        await asyncio.wait_for(running.wait(), timeout=1)

        with caplog.at_level("INFO", "app.worker"):
            signal.raise_signal(signum)
            await asyncio.wait_for(task, timeout=1)

        assert engine.disposed == 1
        assert FakeClient.closed
        assert "stopped" in caplog.messages

    async def test_a_worker_that_ends_on_its_own_also_ends_main(
        self,
        monkeypatch: pytest.MonkeyPatch,
        engine: FakeEngine,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        async def finished(providers: object, sink: object, probes: object) -> None:
            return None

        monkeypatch.setattr("app.worker.run", finished)

        with caplog.at_level("INFO", "app.worker"):
            await asyncio.wait_for(main(), timeout=1)

        assert engine.disposed == 1
        assert "stopped" in caplog.messages

    async def test_a_crashing_worker_still_releases_the_engine(
        self, monkeypatch: pytest.MonkeyPatch, engine: FakeEngine
    ) -> None:
        async def crashing(providers: object, sink: object, probes: object) -> None:
            raise RuntimeError("bug")

        monkeypatch.setattr("app.worker.run", crashing)

        with pytest.raises(RuntimeError, match="bug"):
            await asyncio.wait_for(main(), timeout=1)

        assert engine.disposed == 1
