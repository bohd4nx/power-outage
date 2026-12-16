import json
from datetime import timedelta
from typing import Any

import pytest

from app.regions import Region
from app.schedules import QUEUES
from app.scrapers import ParseError
from app.scrapers.dtek import DtekFact, build_schedule
from app.scrapers.oeoutagedata import MirrorService
from app.scrapers.oeoutagedata.constants import BASE_URL, FILES, MIRRORS
from app.scrapers.oeoutagedata.methods import parse_file
from tests.support.constants import NOW, TODAY, TOMORROW
from tests.support.fixtures import load_fixture
from tests.support.http import FakeHttp


@pytest.fixture
def poltava() -> str:
    return load_fixture("oeoutagedata_poltava.json")


@pytest.fixture
def lviv() -> str:
    return load_fixture("oeoutagedata_lviv.json")


class TestParseFile:
    def test_a_current_file_becomes_todays_schedule_of_twelve_queues(
        self, poltava: str
    ) -> None:
        schedule = parse_file(poltava, Region.POLTAVA, TODAY)

        assert schedule is not None
        assert schedule.region is Region.POLTAVA
        assert list(schedule.days) == [TODAY]
        assert list(schedule.days[TODAY]) == list(QUEUES)

    def test_the_update_time_is_when_the_mirror_refreshed_the_file(
        self, poltava: str
    ) -> None:
        schedule = parse_file(poltava, Region.POLTAVA, TODAY)

        assert schedule is not None
        assert schedule.updated_at.isoformat() == "2026-11-15T22:02:26.749000+00:00"

    def test_the_operators_own_update_stamp_inside_the_file_is_ignored(
        self, poltava: str
    ) -> None:
        schedule = parse_file(poltava, Region.POLTAVA, TODAY)

        assert schedule is not None
        assert schedule.updated_at.isoformat() != "2026-11-15T22:46:00+02:00"

    def test_the_days_are_read_exactly_as_dtek_pages_are(self, poltava: str) -> None:
        fact = DtekFact.model_validate(json.loads(poltava)["fact"])

        mirrored = parse_file(poltava, Region.POLTAVA, TODAY)

        assert mirrored is not None
        assert mirrored.days == build_schedule(fact, Region.POLTAVA).days

    def test_a_possible_outage_in_half_an_hour_reads_as_unknown_for_that_half(
        self, poltava: str
    ) -> None:
        raw = next(iter(json.loads(poltava)["fact"]["data"].values()))["GPV1.1"]
        schedule = parse_file(poltava, Region.POLTAVA, TODAY)
        assert schedule is not None
        slots = schedule.days[TODAY]["1.1"]

        assert (raw["1"], raw["5"]) == ("mfirst", "no")
        assert (slots[:2], slots[8:10]) == ("01", "22")

    def test_a_file_the_mirror_stopped_refreshing_is_no_schedule(
        self, lviv: str
    ) -> None:
        assert parse_file(lviv, Region.LVIV, TODAY) is None

    def test_the_same_file_is_current_on_its_last_day_and_stale_the_day_after(
        self, poltava: str
    ) -> None:
        assert parse_file(poltava, Region.POLTAVA, TODAY) is not None
        assert parse_file(poltava, Region.POLTAVA, TOMORROW) is None

    def test_a_file_with_no_days_is_no_schedule(self) -> None:
        text = json.dumps(
            {
                "lastUpdated": "2026-11-15T22:00:00Z",
                "fact": {"data": [], "update": "16.11.2026 00:00"},
            }
        )

        assert parse_file(text, Region.POLTAVA, TODAY) is None

    @pytest.mark.parametrize(
        "text",
        ["not json", "[]", '{"fact": {}}', '{"lastUpdated": "yesterday", "fact": {}}'],
        ids=["garbage", "list", "no-last-updated", "bad-last-updated"],
    )
    def test_an_unexpected_file_is_a_parse_error(self, text: str) -> None:
        with pytest.raises(ParseError, match="unexpected mirror file format"):
            parse_file(text, Region.POLTAVA, TODAY)

    def test_an_unknown_hour_state_is_a_parse_error(self, poltava: str) -> None:
        data: dict[str, Any] = json.loads(poltava)
        next(iter(data["fact"]["data"].values()))["GPV1.1"]["1"] = "blackout"

        with pytest.raises(ParseError, match="unexpected mirror file format"):
            parse_file(json.dumps(data), Region.POLTAVA, TODAY)

    def test_a_queue_that_does_not_cover_24_hours_is_a_parse_error(
        self, poltava: str
    ) -> None:
        data: dict[str, Any] = json.loads(poltava)
        del next(iter(data["fact"]["data"].values()))["GPV1.1"]["24"]

        with pytest.raises(ParseError, match=r"hours 1\.\.24"):
            parse_file(json.dumps(data), Region.POLTAVA, TODAY)


class TestChernihiv:
    def test_queues_read_slot_by_slot_from_the_live_file(self) -> None:
        schedule = parse_file(
            load_fixture("oeoutagedata_chernihiv.json"), Region.CHERNIHIV, TODAY
        )

        assert schedule is not None
        assert list(schedule.days) == [TODAY]
        # 1.1: "no" in hours 14-16 and 21-23, "first" in hours 17 and 24.
        assert (
            schedule.days[TODAY]["1.1"]
            == "1" * 26 + "2" * 6 + "21" + "1" * 6 + "2" * 6 + "21"
        )
        # 2.1: "second" in hours 3, 11, 24; "no" in 4-6 and 12-16; "first" in 17.
        assert schedule.days[TODAY]["2.1"] == (
            "1" * 4
            + "12"
            + "2" * 6
            + "1" * 8
            + "12"
            + "2" * 10
            + "21"
            + "1" * 12
            + "12"
        )

    def test_a_kyiv_time_labelled_as_utc_is_read_as_kyiv_time(self) -> None:
        schedule = parse_file(
            load_fixture("oeoutagedata_chernihiv.json"), Region.CHERNIHIV, TODAY
        )

        assert schedule is not None
        assert schedule.updated_at.isoformat() == "2026-11-16T12:19:54.282844+02:00"


class TestService:
    @pytest.mark.parametrize("region", list(FILES), ids=lambda region: region.value)
    async def test_every_mirrored_region_reads_its_own_file(
        self, poltava: str, region: Region
    ) -> None:
        http = FakeHttp(poltava)

        result = await MirrorService(http, clock=lambda: NOW).scrape(region)

        assert http.urls == [f"{BASE_URL}/{FILES[region]}"]
        assert result.schedule is not None
        assert result.schedule.region is region

    async def test_a_stale_file_is_a_check_with_no_schedule(self, lviv: str) -> None:
        mirror = MirrorService(FakeHttp(lviv), clock=lambda: NOW)
        result = await mirror.scrape(Region.CHERNIHIV)

        assert result.schedule is None

    async def test_the_day_is_judged_by_the_injected_clock(self, poltava: str) -> None:
        tomorrow = NOW + timedelta(days=1)

        result = await MirrorService(FakeHttp(poltava), clock=lambda: tomorrow).scrape(
            Region.CHERNIHIV
        )

        assert result.schedule is None

    async def test_garbage_from_the_mirror_fails_the_scrape(self) -> None:
        with pytest.raises(ParseError):
            await MirrorService(FakeHttp("{}"), clock=lambda: NOW).scrape(
                Region.CHERNIHIV
            )


class TestTernopil:
    async def test_reads_its_own_file_under_its_own_source(self, poltava: str) -> None:
        http = FakeHttp(poltava)
        service = MirrorService(http, "ternopiloblenerho", lambda: NOW)

        result = await service.scrape(Region.TERNOPIL)

        assert service.source == "ternopiloblenerho"
        assert http.urls == [f"{BASE_URL}/Ternopiloblenerho.json"]
        assert result.schedule is not None
        assert result.schedule.region is Region.TERNOPIL

    def test_no_region_is_mirrored_by_two_sources(self) -> None:
        regions = [region for files in MIRRORS.values() for region in files]

        assert len(regions) == len(set(regions))
