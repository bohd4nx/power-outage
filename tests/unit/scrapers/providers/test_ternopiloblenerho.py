import base64
from datetime import date, datetime, timedelta

import pytest

from app.regions import Region
from app.schedules import QUEUES, UNKNOWN_DAY
from app.scrapers import ParseError
from app.scrapers.ternopiloblenerho import TernopilService
from app.scrapers.ternopiloblenerho.constants import ADDRESSES, KEY_HEADER
from app.scrapers.ternopiloblenerho.methods import (
    build_schedule,
    parse_graphs,
    query_url,
)
from app.utils.dates import TIMEZONE
from tests.support.fixtures import load_fixture
from tests.support.http import FakeHttp

CURRENT = datetime(2026, 12, 16, 23, 0, tzinfo=TIMEZONE)
TODAY = CURRENT.date()
TOMORROW = date(2026, 12, 17)
EMPTY = '{"hydra:member": []}'


def answer() -> str:
    """Відповідь адреси черги 3.2."""
    return load_fixture("ternopiloblenerho_queue.json")


def pages(body: str) -> dict[str, str]:
    """Черга 3.2 відповідає `body`, решта адрес мовчить."""
    found = {
        query_url(queue, address, TODAY): EMPTY for queue, address in ADDRESSES.items()
    }
    found[query_url("3.2", ADDRESSES["3.2"], TODAY)] = body
    return found


class TestBuildSchedule:
    def test_every_queue_without_an_answer_stays_unknown(self) -> None:
        schedule = build_schedule(parse_graphs(answer()), Region.TERNOPIL, TODAY)

        assert schedule is not None
        assert list(schedule.days) == [TODAY, TOMORROW]
        assert set(schedule.days[TODAY]) == set(QUEUES)
        assert schedule.days[TODAY]["1.1"] == UNKNOWN_DAY
        assert schedule.days[TODAY]["3.2"] != UNKNOWN_DAY

    def test_the_creation_time_is_kyiv_time(self) -> None:
        schedule = build_schedule(parse_graphs(answer()), Region.TERNOPIL, TODAY)

        assert schedule is not None
        assert schedule.updated_at.isoformat() == "2026-12-16T21:53:30+02:00"

    def test_a_possible_outage_is_unknown(self) -> None:
        body = answer().replace('"00:00": "0"', '"00:00": "10"')

        schedule = build_schedule(parse_graphs(body), Region.TERNOPIL, TODAY)

        assert schedule is not None
        assert schedule.days[TODAY]["3.2"][0] == "0"

    def test_an_unknown_state_is_a_parse_error(self) -> None:
        body = answer().replace('"00:00": "0"', '"00:00": "7"')

        with pytest.raises(ParseError, match="unknown time or state"):
            build_schedule(parse_graphs(body), Region.TERNOPIL, TODAY)

    def test_a_queue_variant_does_not_stand_in_for_the_queue(self) -> None:
        body = answer().replace('"3.2": {', '"6.2#Пд": {')

        schedule = build_schedule(parse_graphs(body), Region.TERNOPIL, TODAY)

        assert schedule is not None
        assert set(schedule.days[TODAY]) == set(QUEUES)
        assert schedule.days[TODAY]["6.2"] == UNKNOWN_DAY

    def test_old_days_are_not_served(self) -> None:
        later = TODAY + timedelta(days=5)

        assert build_schedule(parse_graphs(answer()), Region.TERNOPIL, later) is None


class TestParseGraphs:
    def test_null_instead_of_a_list_means_nothing_published(self) -> None:
        assert parse_graphs('{"hydra:member": null}') == []

    def test_a_day_that_is_not_text_is_a_parse_error(self) -> None:
        body = answer().replace('"dateGraph": "2026-12-17T00:00:00Z"', '"dateGraph": 5')

        with pytest.raises(ParseError):
            parse_graphs(body)


class TestService:
    async def test_asks_every_queue_with_the_key_of_its_address(self) -> None:
        http = FakeHttp(pages(answer()))

        result = await TernopilService(http, lambda: CURRENT).scrape(Region.TERNOPIL)

        assert result.schedule is not None
        assert len(http.urls) == len(ADDRESSES) == len(QUEUES)
        sent = http.headers[query_url("3.2", ADDRESSES["3.2"], TODAY)]
        assert sent is not None
        assert base64.b64decode(sent[KEY_HEADER]).decode() == ADDRESSES["3.2"]

    async def test_an_address_moved_to_another_queue_is_reported(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        moved = answer().replace('"3.2": {', '"4.1": {')

        await TernopilService(FakeHttp(pages(moved)), lambda: CURRENT).scrape(
            Region.TERNOPIL
        )

        assert "no longer answers for queue 3.2" in caplog.text

    async def test_nothing_published_is_a_check_without_a_schedule(self) -> None:
        http = FakeHttp(pages(EMPTY))

        result = await TernopilService(http, lambda: CURRENT).scrape(Region.TERNOPIL)

        assert result.schedule is None
