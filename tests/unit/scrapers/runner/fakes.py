from collections.abc import Mapping, Sequence

from app.notices import Notice, NoticeKind
from app.regions import Region
from app.scrapers import ScrapeResult
from tests.support.factories import make_schedule

SOURCE = "fake"


def notice(region: Region) -> Notice:
    return Notice(region=region, kinds=[NoticeKind.SCHEDULED], text="Діють відключення")


class FakeProvider:
    """Область -> виняток, який треба підняти, або None для звичайного графіка."""

    source = SOURCE

    def __init__(self, outcomes: Mapping[Region, BaseException | None]) -> None:
        self.outcomes = outcomes
        self.regions: Sequence[Region] = tuple(outcomes)
        self.requested: list[Region] = []
        self.without_schedule: set[Region] = set()
        self.zeros: set[Region] = set()
        self.with_notice: set[Region] = set()

    async def scrape(self, region: Region) -> ScrapeResult:
        self.requested.append(region)
        outcome = self.outcomes[region]
        if outcome is not None:
            raise outcome
        notice_of = notice(region) if region in self.with_notice else None
        if region in self.without_schedule:
            return ScrapeResult(notice=notice_of)
        if region in self.zeros:
            schedule = make_schedule(region, {"1.1": "0" * 48})
        else:
            schedule = make_schedule(region)
        return ScrapeResult(schedule=schedule, notice=notice_of)


class FakeSink:
    """Фіксує виклики; `store_error`, `fail_error` і `prune_error` змушують відповідний
    метод впасти.
    """

    def __init__(
        self,
        changed: set[Region] | None = None,
        removed: int = 0,
        store_error: Exception | None = None,
        fail_error: Exception | None = None,
        prune_error: Exception | None = None,
    ) -> None:
        self.changed = changed or set()
        self.removed = removed
        self.store_error = store_error
        self.fail_error = fail_error
        self.prune_error = prune_error
        self.stored: list[tuple[str, Region, ScrapeResult]] = []
        self.failures: list[tuple[str, Region, str]] = []
        self.prunes = 0

    async def store(
        self, source: str, region: Region, result: ScrapeResult
    ) -> bool | None:
        if self.store_error is not None:
            raise self.store_error
        self.stored.append((source, region, result))
        return None if result.schedule is None else region in self.changed

    async def fail(self, source: str, region: Region, error: str) -> None:
        self.failures.append((source, region, error))
        if self.fail_error is not None:
            raise self.fail_error

    async def prune(self) -> int:
        self.prunes += 1
        if self.prune_error is not None:
            raise self.prune_error
        return self.removed
