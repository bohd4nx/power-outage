from datetime import timedelta

import pytest

from app.core import settings
from app.sources import SOURCE_PRIORITY, source_rank, stale_after
from app.sources.constants import STALE_AFTER_CYCLES


def test_a_region_is_stale_after_the_missed_cycles_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "SCRAPE_INTERVAL_SECONDS", 600)

    assert stale_after() == timedelta(seconds=600 * STALE_AFTER_CYCLES)


class TestSourceRank:
    def test_listed_sources_follow_the_priority_order(self) -> None:
        assert [source_rank(source) for source in SOURCE_PRIORITY] == list(
            range(len(SOURCE_PRIORITY))
        )

    def test_unlisted_sources_come_after_all_listed(self) -> None:
        assert source_rank("some-oblenergo") == len(SOURCE_PRIORITY)

    def test_unlisted_sources_tie(self) -> None:
        assert source_rank("a") == source_rank("b")

    def test_sorting_puts_priority_sources_first(self) -> None:
        ordered = sorted(["other", *reversed(SOURCE_PRIORITY)], key=source_rank)

        assert ordered == [*SOURCE_PRIORITY, "other"]
