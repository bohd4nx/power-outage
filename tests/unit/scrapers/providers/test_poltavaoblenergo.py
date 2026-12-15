import asyncio
import json
import re
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any

import pytest

from app.notices import NoticeKind
from app.regions import Region
from app.schedules import QUEUES, SLOTS_PER_DAY
from app.scrapers import ParseError
from app.scrapers.poltavaoblenergo import PoltavaService
from app.scrapers.poltavaoblenergo.constants import URL
from app.scrapers.poltavaoblenergo.methods import parse_answer
from app.utils.dates import TIMEZONE
from tests.support.constants import NOW, TODAY, TOMORROW
from tests.support.fixtures import load_fixture
from tests.support.http import PostHttp

QUEUE_1_1 = "011111112222220111112222220111112222220111112222"
PUBLISHED_AT = datetime(2026, 11, 15, 22, 46, tzinfo=TIMEZONE)
TODAY_FORM = json.dumps({"date_in": "16-11-2026"})
TOMORROW_FORM = json.dumps({"date_in": "17-11-2026"})


def answer() -> str:
    return load_fixture("poltavaoblenergo_answer.html")


class OverlappingHttp(PostHttp):
    """Жоден запит не завершується, доки не почалися обидва; завтрашній завершується
    раніше за сьогоднішній, тож паралельність і порядок результатів перевіряються
    одночасно.
    """

    def __init__(self, answers: dict[str, str]) -> None:
        super().__init__(answers)
        self.started: list[str] = []
        self.both_started = asyncio.Event()
        self.tomorrow_done = asyncio.Event()

    async def post_text(
        self,
        url: str,
        data: dict[str, Any],
        headers: dict[str, str] | None = None,
        *,
        is_valid: Callable[[str], bool],
    ) -> str:
        self.started.append(data["seldate"])
        if len(self.started) == 2:
            self.both_started.set()
        await asyncio.wait_for(self.both_started.wait(), timeout=1)
        if data["seldate"] == TODAY_FORM:
            await asyncio.wait_for(self.tomorrow_done.wait(), timeout=1)
        else:
            self.tomorrow_done.set()
        return await super().post_text(url, data, headers, is_valid=is_valid)


class TestParseAnswer:
    def test_real_answer_lists_twelve_sub_queues_of_a_day(self) -> None:
        post = parse_answer(answer(), TODAY, NOW)

        assert post is not None
        assert post.day == TODAY
        assert list(post.queues) == list(QUEUES)
        assert {len(slots) for slots in post.queues.values()} == {SLOTS_PER_DAY}

    def test_queue_slots_follow_the_chart_colours(self) -> None:
        post = parse_answer(answer(), TODAY, NOW)

        assert post is not None
        assert post.queues["1.1"] == QUEUE_1_1

    def test_update_time_is_the_one_stated_in_the_answer(self) -> None:
        post = parse_answer(answer(), TODAY, NOW)

        assert post is not None
        assert post.updated_at == PUBLISHED_AT

    def test_answer_without_update_time_is_stamped_with_the_read_time(self) -> None:
        html = re.sub(r"Оновлено:[^<]*", "", answer())

        post = parse_answer(html, TODAY, NOW)

        assert post is not None
        assert post.updated_at == NOW

    def test_update_time_with_unknown_month_falls_back_to_the_read_time(self) -> None:
        html = answer().replace("15 листопада 2026", "15 абрикоса 2026")

        post = parse_answer(html, TODAY, NOW)

        assert post is not None
        assert post.updated_at == NOW

    def test_impossible_update_date_is_a_parse_error(self) -> None:
        html = answer().replace("15 листопада 2026", "31 листопада 2026")

        with pytest.raises(ParseError, match="invalid update time"):
            parse_answer(html, TODAY, NOW)

    def test_an_answer_without_the_table_publishes_nothing(self) -> None:
        html = answer().replace("gpv-table", "other-table")

        assert parse_answer(html, TODAY, NOW) is None

    def test_switching_time_cell_reads_as_unknown(self) -> None:
        post = parse_answer(answer(), TODAY, NOW)

        assert post is not None
        assert post.queues["1.1"][0] == "0"

    def test_intro_is_the_text_before_the_queue_order(self) -> None:
        post = parse_answer(answer(), TODAY, NOW)

        assert post is not None
        assert post.intro.startswith("У зв'язку зі складною ситуацією")
        assert "застосовується ГПВ" in post.intro
        assert "Порядок відключення черг" not in post.intro
        assert "{" not in post.intro

    @pytest.mark.parametrize("html", ["", "  \n"], ids=["empty", "blank"])
    def test_nothing_published_is_no_post(self, html: str) -> None:
        assert parse_answer(html, TODAY, NOW) is None

    def test_styles_and_scripts_do_not_leak_into_the_intro(self) -> None:
        html = "<style>.a{}</style><script>var leak = 1;</script>" + answer()

        post = parse_answer(html, TODAY, NOW)

        assert post is not None
        assert "leak" not in post.intro
        assert ".a{}" not in post.intro

    def test_announcement_without_a_chart_is_no_post(self) -> None:
        html = '<div class="gpvinfodetail">Графіки не застосовуються.</div>'

        assert parse_answer(html, TODAY, NOW) is None

    @pytest.mark.parametrize(
        ("html", "match"),
        [
            pytest.param("<html>Just a moment...</html>", "no announcement", id="waf"),
            pytest.param(
                answer().replace("gpvinfodetail", "something-else"),
                "no announcement",
                id="announcement-block-renamed",
            ),
            pytest.param(
                answer().replace("gpv-s2", "gpv-s9", 1),
                "unknown cell colour",
                id="unknown-colour",
            ),
            pytest.param(
                re.sub(r'<td class="gpv-c[^>]*></td>', "", answer(), count=1),
                "cells, not 48",
                id="missing-cell",
            ),
            pytest.param(
                answer().replace('class="gpv-q', 'class="gpv-x'),
                "no queues",
                id="queue-labels-renamed",
            ),
        ],
    )
    def test_layout_change_is_a_parse_error(self, html: str, match: str) -> None:
        with pytest.raises(ParseError, match=match):
            parse_answer(html, TODAY, NOW)


class TestPoltavaService:
    async def test_asks_for_today_and_tomorrow_with_the_dated_form(self) -> None:
        http = PostHttp({TODAY_FORM: answer()})

        await PoltavaService(http, lambda: NOW).scrape(Region.POLTAVA)

        assert http.urls == [URL, URL]
        assert [(url, data) for url, data, _ in http.posts] == [
            (URL, {"seldate": TODAY_FORM}),
            (URL, {"seldate": TOMORROW_FORM}),
        ]

    async def test_published_today_gives_schedule_and_notice(self) -> None:
        http = PostHttp({TODAY_FORM: answer()})

        result = await PoltavaService(http, lambda: NOW).scrape(Region.POLTAVA)

        assert result.schedule is not None
        assert result.schedule.region is Region.POLTAVA
        assert list(result.schedule.days) == [TODAY]
        assert result.schedule.updated_at == PUBLISHED_AT
        assert result.schedule.days[TODAY]["1.1"] == QUEUE_1_1
        assert result.notice is not None
        assert result.notice.kinds == [NoticeKind.SCHEDULED]
        assert result.notice.text.startswith("У зв'язку зі складною ситуацією")

    async def test_both_days_published_are_both_served(self) -> None:
        tomorrow = answer().replace("16 листопада", "17 листопада")
        http = PostHttp({TODAY_FORM: answer(), TOMORROW_FORM: tomorrow})

        result = await PoltavaService(http, lambda: NOW).scrape(Region.POLTAVA)

        assert result.schedule is not None
        assert list(result.schedule.days) == [TODAY, TOMORROW]

    async def test_empty_answers_are_a_successful_check_with_no_schedule(self) -> None:
        result = await PoltavaService(PostHttp({}), lambda: NOW).scrape(Region.POLTAVA)

        assert (result.schedule, result.notice) == (None, None)

    async def test_announcement_without_chart_gives_no_schedule(self) -> None:
        text = '<div class="gpvinfodetail">Графіки не застосовуються.</div>'

        result = await PoltavaService(PostHttp({"*": text}), lambda: NOW).scrape(
            Region.POLTAVA
        )

        assert (result.schedule, result.notice) == (None, None)

    async def test_changed_layout_fails_the_scrape(self) -> None:
        http = PostHttp({"*": "<html>Just a moment...</html>"})

        with pytest.raises(ParseError):
            await PoltavaService(http, lambda: NOW).scrape(Region.POLTAVA)


class TestPoltavaConcurrency:
    async def test_both_days_are_requested_before_either_completes(self) -> None:
        http = OverlappingHttp({TODAY_FORM: answer()})

        await PoltavaService(http, lambda: NOW).scrape(Region.POLTAVA)

        assert http.started == [TODAY_FORM, TOMORROW_FORM]

    async def test_days_are_merged_in_order_though_tomorrow_completes_first(
        self,
    ) -> None:
        tomorrow = answer().replace("16 листопада", "17 листопада")
        http = OverlappingHttp({TODAY_FORM: answer(), TOMORROW_FORM: tomorrow})

        result = await PoltavaService(http, lambda: NOW).scrape(Region.POLTAVA)

        assert result.schedule is not None
        assert list(result.schedule.days) == [TODAY, TOMORROW]

    async def test_a_parse_error_in_one_day_fails_the_region(self) -> None:
        http = OverlappingHttp(
            {TODAY_FORM: answer(), TOMORROW_FORM: "<html>Just a moment...</html>"}
        )

        with pytest.raises(ParseError, match="no announcement"):
            await PoltavaService(http, lambda: NOW).scrape(Region.POLTAVA)


class TestPoltavaNoticeDay:
    @pytest.mark.parametrize(
        ("clock", "expected"),
        [
            pytest.param(NOW, TODAY, id="now"),
            pytest.param(NOW + timedelta(days=1), TOMORROW, id="a-day-later"),
        ],
    )
    async def test_a_relative_day_in_the_intro_is_counted_from_the_clock(
        self, clock: datetime, expected: date
    ) -> None:
        text = answer().replace("16 листопада 2026 року", "сьогодні")
        http = PostHttp({"*": text})

        result = await PoltavaService(http, lambda: clock).scrape(Region.POLTAVA)

        assert result.notice is not None
        assert result.notice.applies_on == expected
