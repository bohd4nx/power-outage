from datetime import date, datetime

import pytest

from app.notices import NoticeKind
from app.regions import Region
from app.schedules import QUEUES, SLOTS_PER_DAY
from app.scrapers import ParseError
from app.scrapers.ivanofrankivskoblenergo import IvanoFrankivskService
from app.scrapers.ivanofrankivskoblenergo.constants import (
    ARTICLES_URL,
    QUEUE_URL,
)
from app.scrapers.ivanofrankivskoblenergo.methods import build_schedule, extract_notice
from app.utils.dates import TIMEZONE
from tests.support.constants import NOW
from tests.support.fixtures import load_fixture
from tests.support.http import FakeHttp

DAY = date(2026, 11, 22)


def outage() -> str:
    return load_fixture("ivanofrankivskoblenergo_2_1.json")


def quiet(queue: str) -> str:
    return load_fixture("ivanofrankivskoblenergo_1_1.json").replace("1.1", queue)


def answers(**published: str) -> list[str]:
    return [published.get(queue.replace(".", "_"), quiet(queue)) for queue in QUEUES]


class TestBuildSchedule:
    def test_real_answers_give_twelve_queues_of_48_slots(self) -> None:
        schedule = build_schedule(answers(**{"2_1": outage()}), Region.IVANO_FRANKIVSK)

        assert schedule is not None
        assert list(schedule.days) == [DAY]
        assert list(schedule.days[DAY]) == list(QUEUES)
        assert {len(slots) for slots in schedule.days[DAY].values()} == {SLOTS_PER_DAY}

    def test_outage_hours_become_off_slots_and_an_empty_queue_has_power(self) -> None:
        schedule = build_schedule(answers(**{"2_1": outage()}), Region.IVANO_FRANKIVSK)

        assert schedule is not None
        assert schedule.days[DAY]["2.1"] == "1" * 44 + "2" * 4
        assert schedule.days[DAY]["1.1"] == "1" * SLOTS_PER_DAY

    def test_the_approval_time_is_the_update_time(self) -> None:
        schedule = build_schedule(answers(**{"2_1": outage()}), Region.IVANO_FRANKIVSK)

        assert schedule is not None
        assert schedule.updated_at == datetime(2026, 11, 22, 19, 36, tzinfo=TIMEZONE)

    def test_both_days_are_served_when_the_operator_publishes_tomorrow(self) -> None:
        def two_days(queue: str) -> str:
            today = quiet(queue)
            return "[" + today[1:-1] + "," + today[1:-1].replace("22.11", "23.11") + "]"

        schedule = build_schedule(
            [two_days(queue) for queue in QUEUES], Region.IVANO_FRANKIVSK
        )

        assert schedule is not None
        assert list(schedule.days) == [DAY, date(2026, 11, 23)]

    def test_no_entries_in_any_queue_means_nothing_is_published(self) -> None:
        assert build_schedule(["[]"] * len(QUEUES), Region.IVANO_FRANKIVSK) is None

    def test_a_day_missing_for_some_queues_is_a_parse_error(self) -> None:
        partial = answers()
        partial[0] = "[]"

        with pytest.raises(ParseError, match="11 queues only"):
            build_schedule(partial, Region.IVANO_FRANKIVSK)

    def test_an_unknown_status_is_a_parse_error(self) -> None:
        with pytest.raises(ParseError, match=r"unknown status in queue 2\.1"):
            build_schedule(
                answers(**{"2_1": outage().replace('"status":1', '"status":2')}),
                Region.IVANO_FRANKIVSK,
            )

    def test_an_interval_not_in_the_time_format_is_a_parse_error(self) -> None:
        with pytest.raises(ParseError, match="unreadable outage intervals"):
            build_schedule(
                answers(**{"2_1": outage().replace('"from":"22:00"', '"from":"2200"')}),
                Region.IVANO_FRANKIVSK,
            )

    def test_not_a_list_is_a_parse_error(self) -> None:
        with pytest.raises(ParseError):
            build_schedule(["{}"] * len(QUEUES), Region.IVANO_FRANKIVSK)


def articles() -> str:
    return load_fixture("ivanofrankivskoblenergo_articles.html")


class TestExtractNotice:
    def test_a_fresh_article_title_about_the_schedule_is_the_notice(self) -> None:
        notice = extract_notice(articles(), Region.IVANO_FRANKIVSK, date(2026, 10, 16))

        assert notice is not None
        assert notice.kinds == [NoticeKind.SCHEDULED]
        assert notice.text.endswith("тестування ГПВ")

    def test_an_article_older_than_two_days_is_not_an_announcement(self) -> None:
        assert (
            extract_notice(articles(), Region.IVANO_FRANKIVSK, date(2026, 10, 19))
            is None
        )

    def test_a_feed_without_regime_articles_gives_no_notice(self) -> None:
        assert (
            extract_notice(articles(), Region.IVANO_FRANKIVSK, date(2026, 11, 20))
            is None
        )

    def test_a_page_without_articles_gives_no_notice(self) -> None:
        assert extract_notice("<div></div>", Region.IVANO_FRANKIVSK, DAY) is None


class TestService:
    async def test_polls_every_queue_once(self) -> None:
        http = FakeHttp(
            {QUEUE_URL.format(queue=q): quiet(q) for q in QUEUES}
            | {ARTICLES_URL: articles()}
        )

        result = await IvanoFrankivskService(http, lambda: NOW).scrape(
            Region.IVANO_FRANKIVSK
        )

        assert result.schedule is not None
        assert result.notice is None
        assert sorted(http.urls) == sorted(
            [QUEUE_URL.format(queue=q) for q in QUEUES] + [ARTICLES_URL]
        )

    async def test_empty_answers_are_a_successful_check_without_a_schedule(
        self,
    ) -> None:
        http = FakeHttp(
            {QUEUE_URL.format(queue=q): "[]" for q in QUEUES}
            | {ARTICLES_URL: articles()}
        )

        result = await IvanoFrankivskService(http, lambda: NOW).scrape(
            Region.IVANO_FRANKIVSK
        )

        assert result.schedule is None
