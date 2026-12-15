import asyncio
from datetime import timedelta

import pytest

from app.regions import Region
from app.scrapers import (
    CycleResult,
    ParseError,
    ScrapeError,
    ScrapeResult,
    SourceBlockedError,
    scrape_all,
)
from app.scrapers.runner.constants import MAX_CONCURRENCY
from app.scrapers.runner.enums import Outcome
from app.scrapers.runner.service import scrape_region
from tests.support.factories import cycle_counts, make_schedule
from tests.unit.scrapers.runner.fakes import FakeProvider, FakeSink, notice

LOGGER = "app.scrapers.runner.service"


async def outcome_of(provider: FakeProvider, sink: FakeSink, region: Region) -> Outcome:
    report = await scrape_region(provider, region, sink, asyncio.Semaphore(1))
    return report.outcome


class TestScrapeRegion:
    async def test_a_changed_schedule_is_stored(self) -> None:
        provider = FakeProvider({Region.KYIV: None})
        sink = FakeSink(changed={Region.KYIV})

        outcome = await outcome_of(provider, sink, Region.KYIV)

        assert outcome is Outcome.STORED
        assert [(source, region) for source, region, _ in sink.stored] == [
            ("fake", Region.KYIV)
        ]
        assert sink.failures == []

    async def test_the_whole_result_goes_to_the_sink_in_one_call(self) -> None:
        provider = FakeProvider({Region.KYIV: None})
        provider.with_notice = {Region.KYIV}
        sink = FakeSink()

        await outcome_of(provider, sink, Region.KYIV)

        result = sink.stored[0][2]
        assert (result.schedule, result.notice) == (
            make_schedule(Region.KYIV),
            notice(Region.KYIV),
        )

    async def test_a_schedule_equal_to_the_stored_one_is_unchanged(self) -> None:
        provider = FakeProvider({Region.KYIV: None})
        sink = FakeSink()

        outcome = await outcome_of(provider, sink, Region.KYIV)

        assert outcome is Outcome.UNCHANGED
        assert sink.failures == []

    async def test_a_source_without_a_schedule_is_an_empty_successful_check(
        self,
    ) -> None:
        provider = FakeProvider({Region.DONETSK: None})
        provider.without_schedule = {Region.DONETSK}
        sink = FakeSink()

        outcome = await outcome_of(provider, sink, Region.DONETSK)

        assert outcome is Outcome.EMPTY
        assert sink.failures == []
        assert len(sink.stored) == 1

    async def test_a_notice_without_a_schedule_still_reaches_the_sink(self) -> None:
        provider = FakeProvider({Region.DONETSK: None})
        provider.without_schedule = {Region.DONETSK}
        provider.with_notice = {Region.DONETSK}
        sink = FakeSink()

        await outcome_of(provider, sink, Region.DONETSK)

        assert sink.stored[0][2].notice == notice(Region.DONETSK)

    async def test_a_parse_error_fails_the_region_and_is_logged_as_an_error(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        provider = FakeProvider({Region.KYIV: ParseError("layout")})
        sink = FakeSink()

        with caplog.at_level("DEBUG", LOGGER):
            outcome = await outcome_of(provider, sink, Region.KYIV)

        assert outcome is Outcome.FAILED
        assert sink.failures == [("fake", Region.KYIV, "ParseError: layout")]
        assert [(r.levelname, r.getMessage()) for r in caplog.records] == [
            ("ERROR", "fake/kyiv: ParseError: layout")
        ]

    async def test_a_scrape_error_fails_the_region_and_is_logged_as_a_warning(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        provider = FakeProvider({Region.KYIV: SourceBlockedError("waf")})
        sink = FakeSink()

        with caplog.at_level("DEBUG", LOGGER):
            outcome = await outcome_of(provider, sink, Region.KYIV)

        assert outcome is Outcome.FAILED
        assert sink.failures == [("fake", Region.KYIV, "SourceBlockedError: waf")]
        assert [(r.levelname, r.getMessage()) for r in caplog.records] == [
            ("WARNING", "fake/kyiv: SourceBlockedError: waf")
        ]

    async def test_an_unexpected_error_is_contained_and_logged_with_traceback(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        provider = FakeProvider({Region.KYIV: RuntimeError("bug")})
        sink = FakeSink()

        with caplog.at_level("DEBUG", LOGGER):
            outcome = await outcome_of(provider, sink, Region.KYIV)

        assert outcome is Outcome.FAILED
        assert sink.failures == [("fake", Region.KYIV, "RuntimeError: bug")]
        assert "fake/kyiv: unexpected failure" in caplog.text
        assert "RuntimeError: bug" in caplog.text

    async def test_a_failed_scrape_stores_nothing(self) -> None:
        provider = FakeProvider({Region.KYIV: ScrapeError("boom")})
        sink = FakeSink()

        await outcome_of(provider, sink, Region.KYIV)

        assert sink.stored == []

    async def test_a_cancellation_is_not_swallowed_nor_recorded_as_a_failure(
        self,
    ) -> None:
        provider = FakeProvider({Region.KYIV: asyncio.CancelledError()})
        sink = FakeSink()

        with pytest.raises(asyncio.CancelledError):
            await outcome_of(provider, sink, Region.KYIV)

        assert sink.failures == []

    async def test_a_store_failure_fails_the_region_and_records_the_error(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        provider = FakeProvider({Region.KYIV: None})
        sink = FakeSink(store_error=ConnectionRefusedError("db"))

        with caplog.at_level("DEBUG", LOGGER):
            outcome = await outcome_of(provider, sink, Region.KYIV)

        assert outcome is Outcome.FAILED
        assert sink.failures == [("fake", Region.KYIV, "ConnectionRefusedError: db")]
        assert "fake/kyiv: unexpected failure" in caplog.text

    async def test_a_failing_status_write_is_logged_and_the_region_stays_failed(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        provider = FakeProvider({Region.KYIV: ScrapeError("boom")})
        sink = FakeSink(fail_error=ConnectionRefusedError("db"))

        with caplog.at_level("ERROR", LOGGER):
            outcome = await outcome_of(provider, sink, Region.KYIV)

        assert outcome is Outcome.FAILED
        assert "fake/kyiv: could not record the scrape status" in caplog.text

    async def test_a_failing_status_write_after_a_store_failure_is_swallowed(
        self,
    ) -> None:
        provider = FakeProvider({Region.KYIV: None})
        sink = FakeSink(
            store_error=ConnectionRefusedError("db"),
            fail_error=ConnectionRefusedError("db"),
        )

        assert await outcome_of(provider, sink, Region.KYIV) is Outcome.FAILED

    async def test_a_success_never_calls_fail(self) -> None:
        provider = FakeProvider({Region.KYIV: None})
        sink = FakeSink(fail_error=ConnectionRefusedError("db"))

        outcome = await outcome_of(provider, sink, Region.KYIV)

        assert outcome is Outcome.UNCHANGED
        assert sink.failures == []


class HangingProvider(FakeProvider):
    """Область, яку треба зависнути, ніколи не відповідає."""

    def __init__(self, outcomes: dict[Region, Exception | None], hung: set[Region]):
        super().__init__(outcomes)
        self.hung = hung

    async def scrape(self, region: Region) -> ScrapeResult:
        if region in self.hung:
            await asyncio.Event().wait()
        return await super().scrape(region)


class TestRegionTimeout:
    @pytest.fixture(autouse=True)
    def short_limit(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr("app.scrapers.runner.service.REGION_TIMEOUT", 0.01)

    async def test_a_hung_provider_fails_the_region_and_records_the_timeout(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        provider = HangingProvider({Region.KYIV: None}, hung={Region.KYIV})
        sink = FakeSink()

        with caplog.at_level("DEBUG", LOGGER):
            outcome = await outcome_of(provider, sink, Region.KYIV)

        assert outcome is Outcome.FAILED
        assert [(source, region) for source, region, _ in sink.failures] == [
            ("fake", Region.KYIV)
        ]
        assert sink.failures[0][2].startswith("TimeoutError")
        assert [r.levelname for r in caplog.records] == ["WARNING"]
        assert "fake/kyiv" in caplog.records[0].getMessage()

    async def test_a_timed_out_region_writes_nothing(self) -> None:
        provider = HangingProvider({Region.KYIV: None}, hung={Region.KYIV})
        sink = FakeSink()

        await outcome_of(provider, sink, Region.KYIV)

        assert sink.stored == []

    async def test_a_hung_region_releases_its_place_for_the_next_one(self) -> None:
        provider = HangingProvider(
            {Region.KYIV: None, Region.ODESA: None}, hung={Region.KYIV}
        )
        sink = FakeSink(changed={Region.ODESA})
        semaphore = asyncio.Semaphore(1)

        outcomes = await asyncio.gather(
            scrape_region(provider, Region.KYIV, sink, semaphore),
            scrape_region(provider, Region.ODESA, sink, semaphore),
        )

        assert tuple(report.outcome for report in outcomes) == (
            Outcome.FAILED,
            Outcome.STORED,
        )

    async def test_a_hung_region_is_counted_as_failed_in_the_cycle(self) -> None:
        provider = HangingProvider(
            {Region.KYIV: None, Region.ODESA: None}, hung={Region.KYIV}
        )

        result = await scrape_all([provider], FakeSink())

        assert cycle_counts(result) == (0, 1, 0, 1)


class TestScrapeAll:
    async def test_counts_every_outcome(self) -> None:
        provider = FakeProvider(
            {
                Region.KYIV: None,
                Region.ODESA: None,
                Region.DONETSK: None,
                Region.LVIV: ParseError("layout"),
                Region.POLTAVA: RuntimeError("bug"),
            }
        )
        provider.without_schedule = {Region.DONETSK}
        sink = FakeSink(changed={Region.KYIV})

        result = await scrape_all([provider], sink)

        assert cycle_counts(result) == (1, 1, 1, 2)

    async def test_a_failing_region_does_not_stop_the_others(self) -> None:
        provider = FakeProvider(
            {Region.KYIV: SourceBlockedError("waf"), Region.ODESA: None}
        )
        sink = FakeSink(changed={Region.ODESA})

        result = await scrape_all([provider], sink)

        assert cycle_counts(result) == (1, 0, 0, 1)
        assert [region for _, region, _ in sink.stored] == [Region.ODESA]

    async def test_scrapes_every_region_of_every_provider(self) -> None:
        first = FakeProvider({Region.KYIV: None, Region.ODESA: None})
        second = FakeProvider({Region.KYIV: None})
        sink = FakeSink()

        result = await scrape_all([first, second], sink)

        assert result.unchanged == 3
        assert (first.requested, second.requested) == (
            [Region.KYIV, Region.ODESA],
            [Region.KYIV],
        )

    async def test_no_providers_is_an_empty_cycle(self) -> None:
        assert await scrape_all([], FakeSink()) == CycleResult()

    async def test_regions_run_in_parallel_but_bounded(self) -> None:
        regions = tuple(Region)[: MAX_CONCURRENCY * 3]
        running = peak = 0
        saturated = asyncio.Event()

        class SlowProvider(FakeProvider):
            async def scrape(self, region: Region) -> ScrapeResult:
                nonlocal running, peak
                running += 1
                peak = max(peak, running)
                if running == MAX_CONCURRENCY:
                    saturated.set()
                # Захист від зависання, якщо обмеження виявилося нижчим за очікуване.
                await asyncio.wait_for(saturated.wait(), timeout=1)
                running -= 1
                return ScrapeResult(schedule=make_schedule(region))

        provider = SlowProvider(dict.fromkeys(regions))

        result = await scrape_all([provider], FakeSink(changed=set(regions)))

        assert result.stored == len(regions)
        assert peak == MAX_CONCURRENCY


class TestCycleReports:
    async def test_regions_are_counted_once_however_many_sources_they_have(
        self,
    ) -> None:
        first = FakeProvider({Region.KYIV: None, Region.ODESA: ParseError("bad")})
        second = FakeProvider({Region.KYIV: ParseError("bad")})

        result = await scrape_all([first, second], FakeSink())

        assert result.scraped == {Region.KYIV}
        assert result.failing == {Region.KYIV, Region.ODESA}
        assert cycle_counts(result) == (0, 1, 0, 2)

    async def test_published_days_are_those_with_real_hours(self) -> None:
        provider = FakeProvider({Region.KYIV: None, Region.ODESA: None})

        result = await scrape_all([provider], FakeSink())

        (day,) = make_schedule(Region.KYIV).days
        assert result.published_on(day) == {Region.KYIV, Region.ODESA}
        assert result.published_on(day + timedelta(days=1)) == frozenset()

    async def test_a_day_of_zeros_is_not_published(self) -> None:
        provider = FakeProvider({Region.KYIV: None})
        provider.zeros = {Region.KYIV}

        result = await scrape_all([provider], FakeSink())

        assert result.published_on(next(iter(make_schedule().days))) == frozenset()

    async def test_a_failed_visit_publishes_nothing(self) -> None:
        provider = FakeProvider({Region.KYIV: ParseError("layout")})

        result = await scrape_all([provider], FakeSink())

        assert result.reports[0].published == frozenset()
