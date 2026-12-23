import json
from datetime import UTC, datetime
from typing import Any

import pytest

from app.regions import Region
from app.schedules import QUEUES, RegionSchedule
from app.scrapers import ParseError
from app.scrapers.mykolaivoblenergo import MykolaivService
from app.scrapers.mykolaivoblenergo.constants import (
    QUEUES_URL,
    SCHEDULES_URL,
    SLOTS_URL,
)
from app.scrapers.mykolaivoblenergo.methods import build_schedule
from tests.support.constants import NOW, TODAY
from tests.support.fixtures import load_fixture
from tests.support.http import FakeHttp

FALLBACK = datetime(2026, 11, 16, 3, 0, tzinfo=UTC)
MIDNIGHT = "2026-11-15T22:00:00Z"  # київська опівніч доби TODAY


def build(**replaced: str) -> RegionSchedule | None:
    """Документи фікстур, у яких підмінено будь-які з queues, slots, schedules."""
    documents = {
        name: load_fixture(f"mykolaiv_{name}.json")
        for name in ("queues", "slots", "schedules")
    }
    documents.update(replaced)
    return build_schedule(
        documents["queues"],
        documents["slots"],
        documents["schedules"],
        Region.MYKOLAIV,
        FALLBACK,
    )


def entry(slot: int, kind: str = "OFF", queue: int = 14) -> dict[str, Any]:
    return {
        "time_series_id": slot,
        "outage_queue_id": queue,
        "type": kind,
        "updated_at": "2026-11-15T23:00:00Z",
    }


def day_of(*series: dict[str, Any], start: str = MIDNIGHT) -> str:
    return json.dumps([{"id": 1, "from": start, "series": list(series)}])


class TestBuildSchedule:
    def test_the_real_responses_become_one_day_of_twelve_queues(self) -> None:
        schedule = build()

        assert schedule is not None
        assert schedule.region is Region.MYKOLAIV
        assert list(schedule.days) == [TODAY]
        assert list(schedule.days[TODAY]) == list(QUEUES)

    def test_outages_and_possible_outages_land_in_their_slots(self) -> None:
        # 1.1: 07:00 можливе, 07:30-10:00 відключення, 10:00 можливе.
        schedule = build()

        assert schedule is not None
        assert schedule.days[TODAY]["1.1"][14:21] == "0222220"

    def test_a_slot_nobody_mentions_has_power(self) -> None:
        schedule = build()

        assert schedule is not None
        assert schedule.days[TODAY]["1.1"][:14] == "1" * 14

    def test_updated_at_is_the_latest_entry_time_in_kyiv_time(self) -> None:
        schedule = build()

        assert schedule is not None
        assert schedule.updated_at.isoformat() == "2026-11-16T01:31:55+02:00"

    def test_a_day_with_no_entries_is_all_power_on_and_uses_the_fallback_time(
        self,
    ) -> None:
        schedule = build(schedules=day_of())

        assert schedule is not None
        assert set("".join(schedule.days[TODAY].values())) == {"1"}
        assert schedule.updated_at == FALLBACK

    def test_no_listed_day_means_the_operator_publishes_nothing(self) -> None:
        assert build(schedules="[]") is None

    def test_the_day_is_the_kyiv_date_of_the_local_midnight(self) -> None:
        schedule = build(schedules=day_of(start="2026-11-16T22:00:00Z"))

        assert schedule is not None
        assert list(schedule.days) == [datetime(2026, 11, 17).date()]

    @pytest.mark.parametrize(
        ("kinds", "expected"),
        [
            (("PROBABLY_OFF", "OFF"), "2"),
            (("OFF", "PROBABLY_OFF"), "2"),
            (("SURE_OFF",), "2"),
            (("PROBABLY_OFF",), "0"),
            (("POSSIBLE_OUTAGE",), "0"),
        ],
        ids=[
            "off-after-probable",
            "probable-after-off",
            "sure-off",
            "probable",
            "possible",
        ],
    )
    def test_the_surer_outage_wins_when_entries_overlap(
        self, kinds: tuple[str, ...], expected: str
    ) -> None:
        schedule = build(schedules=day_of(*(entry(1, kind) for kind in kinds)))

        assert schedule is not None
        assert schedule.days[TODAY]["1.1"][0] == expected

    def test_several_items_of_one_day_are_merged(self) -> None:
        items = [
            {"id": 1, "from": MIDNIGHT, "series": [entry(1)]},
            {"id": 2, "from": MIDNIGHT, "series": [entry(2)]},
        ]

        schedule = build(schedules=json.dumps(items))

        assert schedule is not None
        assert schedule.days[TODAY]["1.1"][:3] == "221"

    def test_two_days_are_both_kept(self) -> None:
        items = [
            {"id": 1, "from": MIDNIGHT, "series": [entry(1)]},
            {"id": 2, "from": "2026-11-16T22:00:00Z", "series": [entry(2)]},
        ]

        schedule = build(schedules=json.dumps(items))

        assert schedule is not None
        assert len(schedule.days) == 2

    def test_entries_of_other_queue_kinds_are_ignored(self) -> None:
        schedule = build(schedules=day_of(entry(1, queue=1)))

        assert schedule is not None
        assert set("".join(schedule.days[TODAY].values())) == {"1"}

    def test_entries_of_other_queue_kinds_are_reported_in_the_log(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level("WARNING"):
            build(schedules=day_of(entry(1, queue=12), entry(2, queue=11)))

        assert (
            "mykolaivska-oblast: schedule lists unread queues [11, 12]" in caplog.text
        )

    def test_a_schedule_of_the_queues_we_read_logs_nothing(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level("WARNING"):
            build(schedules=day_of(entry(1)))

        assert caplog.text == ""

    @pytest.mark.parametrize(
        ("document", "text"),
        [
            ("queues", '{"not": "a list"}'),
            ("slots", '[{"id": "x"}]'),
            ("schedules", '[{"from": "yesterday", "series": []}]'),
            ("schedules", day_of(entry(1, "BROKEN"))),
            ("schedules", "not json"),
        ],
        ids=["queues", "slots", "date", "slot-type", "garbage"],
    )
    def test_an_unexpected_shape_is_a_parse_error(
        self, document: str, text: str
    ) -> None:
        with pytest.raises(ParseError, match="unexpected"):
            build(**{document: text})

    def test_an_entry_for_an_unknown_time_slot_is_a_parse_error(self) -> None:
        with pytest.raises(ParseError, match="unknown time slot 999"):
            build(schedules=day_of(entry(999)))


class TestService:
    @pytest.fixture
    def documents(self) -> dict[str, str]:
        return {
            QUEUES_URL: load_fixture("mykolaiv_queues.json"),
            SLOTS_URL: load_fixture("mykolaiv_slots.json"),
            SCHEDULES_URL: load_fixture("mykolaiv_schedules.json"),
        }

    async def test_the_service_fetches_all_three_lists_and_builds_the_schedule(
        self, documents: dict[str, str]
    ) -> None:
        http = FakeHttp(documents)

        result = await MykolaivService(http, lambda: NOW).scrape(Region.MYKOLAIV)

        assert sorted(http.urls) == sorted(documents)
        assert result.schedule is not None
        assert result.schedule.region is Region.MYKOLAIV

    async def test_an_empty_schedule_list_is_a_check_with_no_schedule(
        self, documents: dict[str, str]
    ) -> None:
        http = FakeHttp(documents | {SCHEDULES_URL: "[]"})

        result = await MykolaivService(http, lambda: NOW).scrape(Region.MYKOLAIV)

        assert result.schedule is None

    async def test_the_clock_is_the_updated_at_of_a_day_without_entries(
        self, documents: dict[str, str]
    ) -> None:
        http = FakeHttp(documents | {SCHEDULES_URL: day_of()})

        result = await MykolaivService(http, lambda: NOW).scrape(Region.MYKOLAIV)

        assert result.schedule is not None
        assert result.schedule.updated_at == NOW
