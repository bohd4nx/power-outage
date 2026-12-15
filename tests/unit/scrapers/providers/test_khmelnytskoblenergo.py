from datetime import date, datetime

import pytest

from app.notices import NoticeKind
from app.regions import Region
from app.schedules import QUEUES
from app.scrapers import ParseError, PostsService, remainder_slot, schedule_from_posts
from app.scrapers.khmelnytskoblenergo import SITE
from app.scrapers.khmelnytskoblenergo.methods import parse_post, read_updated_at
from app.utils.dates import TIMEZONE
from tests.support.constants import NOW, TODAY
from tests.support.factories import day_slots
from tests.support.fixtures import load_fixture
from tests.support.http import FakeHttp

POST_PATH = "/post/prognoz-gpv-na-16-listopada.html"
QUEUE_1_1 = "1" * 20 + "2" * 8 + "1" * 12 + "2" * 8


@pytest.fixture
def index() -> str:
    return load_fixture("khmelnytskoblenergo_index.html")


@pytest.fixture
def post() -> str:
    return load_fixture("khmelnytskoblenergo_post.html")


class TestFind:
    def test_the_home_page_links_the_post_for_today_only(self, index: str) -> None:
        assert SITE.find(index, NOW) == [POST_PATH]

    def test_a_post_of_another_day_is_followed_on_its_own_day(self, index: str) -> None:
        other_day = datetime(2026, 11, 14, 22, 0, tzinfo=TIMEZONE)

        assert SITE.find(index, other_day) == ["/post/prognoz-gpv-na-14-listopada.html"]

    @pytest.mark.parametrize(
        "slug",
        [
            "prognoz-gpv-na-16-listopada",
            "pogodinni-vidkljuchennja-na-16-listopada",
            "prognoz-obmezhen-na-16-listopada",
        ],
    )
    def test_every_title_the_operator_uses_for_a_day_post_is_followed(
        self, slug: str
    ) -> None:
        index = f'<a href="/post/{slug}.html"></a>'

        assert SITE.find(index, NOW) == [f"/post/{slug}.html"]

    def test_news_that_is_not_a_day_post_is_not_followed(self) -> None:
        index = '<a href="/post/blitsreportazh-13112026-r-onovlennja.html"></a>'

        assert SITE.find(index, NOW) == []


class TestParsePost:
    def test_the_real_post_gives_twelve_sub_queues_for_the_day(self, post: str) -> None:
        parsed = parse_post(post, NOW)

        assert parsed is not None
        assert parsed.day == TODAY
        assert list(parsed.queues) == list(QUEUES)
        assert parsed.queues["1.1"] == QUEUE_1_1

    def test_the_update_time_in_the_title_is_used(self, post: str) -> None:
        parsed = parse_post(post, NOW)

        assert parsed is not None
        assert parsed.updated_at == datetime(2026, 11, 15, 23, 0, tzinfo=TIMEZONE)

    def test_only_the_newest_version_of_the_post_is_read(self, post: str) -> None:
        html = post.replace("Підчерга 6.1 – 06:00-10:00.<br>", "", 1)
        assert html.count("Підчерга 6.1") == 1

        parsed = parse_post(html, NOW)

        assert parsed is not None
        assert parsed.queues["6.1"] == "1" * 48

    def test_a_sub_queue_without_outages_is_all_power(self, post: str) -> None:
        html = post.replace("Підчерга 2.2 – 10:00-14:00; 21:00-24:00.", "")

        parsed = parse_post(html, NOW)

        assert parsed is not None
        assert list(parsed.queues) == list(QUEUES)
        assert parsed.queues["2.2"] == "1" * 48

    def test_a_post_without_an_update_time_is_stamped_with_the_read_time(
        self, post: str
    ) -> None:
        html = post.replace("(ОНОВЛЕНО, 23:00)", "").replace("(оновлено о 23:00)", "")

        parsed = parse_post(html, NOW)

        assert parsed is not None
        assert parsed.updated_at == NOW

    def test_an_update_time_off_the_clock_is_a_parse_error(self, post: str) -> None:
        with pytest.raises(ParseError, match="unreadable time"):
            parse_post(post.replace("ОНОВЛЕНО, 23:00", "ОНОВЛЕНО, 25:00"), NOW)

    def test_the_announcement_is_the_text_before_the_queues(self, post: str) -> None:
        parsed = parse_post(post, NOW)

        assert parsed is not None
        assert parsed.intro.startswith("За розпорядженням НЕК")
        assert "Підчерга" not in parsed.intro

    def test_a_post_that_lists_no_queues_is_not_a_schedule(self) -> None:
        html = '<h1>Прогноз ГПВ на 16 листопада</h1><div class="post">Без графіка</div>'

        assert parse_post(html, NOW) is None

    def test_an_older_version_without_queues_is_skipped(self) -> None:
        html = (
            "<h1>Прогноз ГПВ на 16 листопада (ОНОВЛЕНО, 02:00)</h1>"
            '<div class="post">За розпорядженням НЕК. Підчерга 1.1: 10:00 - 12:00 '
            "За розпорядженням НЕК попередній текст без черг</div>"
        )

        parsed = parse_post(html, NOW)

        assert parsed is not None
        assert parsed.earlier == ()

    @pytest.mark.parametrize(
        "html",
        ["<html></html>", "<h1>Прогноз ГПВ на 16 листопада</h1>"],
        ids=["empty", "no-body"],
    )
    def test_a_page_without_its_layout_is_a_parse_error(self, html: str) -> None:
        with pytest.raises(ParseError, match="layout changed"):
            parse_post(html, NOW)

    def test_a_schedule_without_a_day_in_its_title_is_a_parse_error(
        self, post: str
    ) -> None:
        with pytest.raises(ParseError, match="no day in the heading"):
            parse_post(post.replace("на 16 листопада (ОНОВЛЕНО", "(ОНОВЛЕНО", 1), NOW)


AFTERNOON_16 = datetime(2026, 11, 16, 16, 0, tzinfo=TIMEZONE)
AFTERNOON_15 = datetime(2026, 11, 15, 18, 0, tzinfo=TIMEZONE)


@pytest.fixture
def update_post() -> str:
    return load_fixture("khmelnytskoblenergo_post_update.html")


@pytest.fixture
def stack_post() -> str:
    return load_fixture("khmelnytskoblenergo_post_stack.html")


class TestStackedVersions:
    def test_every_version_of_the_post_is_read_newest_first(
        self, update_post: str
    ) -> None:
        parsed = parse_post(update_post, AFTERNOON_16)

        assert parsed is not None
        assert [parsed.updated_at, *(v.updated_at for v in parsed.earlier)][:2] == [
            datetime(2026, 11, 16, 15, 0, tzinfo=TIMEZONE),
            datetime(2026, 11, 15, 23, 0, tzinfo=TIMEZONE),
        ]
        assert len(parsed.earlier) == 2

    def test_only_the_newest_is_the_remainder_of_the_day(
        self, update_post: str
    ) -> None:
        parsed = parse_post(update_post, AFTERNOON_16)

        assert parsed is not None
        assert remainder_slot(parsed) == 30
        assert [remainder_slot(v) for v in parsed.earlier] == [None, None]

    def test_a_version_with_a_bare_time_is_dated_before_the_next_newer_one(
        self, stack_post: str
    ) -> None:
        parsed = parse_post(stack_post, AFTERNOON_15)

        assert parsed is not None
        assert [remainder_slot(v) for v in (parsed, *parsed.earlier)] == [34, 32, None]
        assert parsed.earlier[0].updated_at == datetime(
            2026, 11, 15, 16, 0, tzinfo=TIMEZONE
        )

    def test_the_whole_day_versions_have_every_sub_queue(
        self, update_post: str
    ) -> None:
        parsed = parse_post(update_post, AFTERNOON_16)

        assert parsed is not None
        assert all(len(v.queues) == 12 for v in parsed.earlier)

    def test_the_hours_before_the_update_come_from_the_older_versions(
        self, update_post: str
    ) -> None:
        schedule = merged_day(update_post, AFTERNOON_16, TODAY)

        assert schedule["1.1"] == day_slots((10, 14), (20, 24))
        assert schedule["2.2"] == day_slots((10, 14), (21, 24))
        assert schedule["5.1"] == day_slots((6, 10), (18, 20))
        assert schedule["6.1"] == day_slots((6, 10), (15, 18))

    def test_a_chain_of_updates_in_one_post_is_merged_step_by_step(
        self, stack_post: str
    ) -> None:
        schedule = merged_day(stack_post, AFTERNOON_15, date(2026, 11, 15))

        assert schedule["3.1"] == day_slots((17, 19), (22, 24))
        assert schedule["2.1"] == day_slots((19, 22))
        assert schedule["1.1"] == day_slots((19, 22))
        assert len(schedule) == 12

    def test_a_sub_queue_missing_from_the_update_has_no_outage_from_then_on(
        self, update_post: str
    ) -> None:
        html = update_post.replace("Підчерга 3.1 – 14:00-18:00.", "", 1)

        schedule = merged_day(html, AFTERNOON_16, TODAY)

        assert schedule["3.1"] == day_slots((1, 3), (14, 15))


def merged_day(html: str, current: datetime, day: date) -> dict[str, str]:
    parsed = parse_post(html, current)
    assert parsed is not None
    result = schedule_from_posts(Region.KHMELNYTSKYI, [parsed], current.date())
    assert result.schedule is not None
    return result.schedule.days[day]


class TestReadUpdatedAt:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("ОНОВЛЕНО, 23:00", datetime(2026, 11, 15, 23, 0, tzinfo=TIMEZONE)),
            ("оновлено о 2:05", datetime(2026, 11, 16, 2, 5, tzinfo=TIMEZONE)),
            ("Оновлено 07:30", datetime(2026, 11, 15, 7, 30, tzinfo=TIMEZONE)),
        ],
        ids=["comma-evening", "at-earlier-today", "plain-ahead-of-now"],
    )
    def test_the_time_of_day_is_the_latest_such_moment_not_after_now(
        self, text: str, expected: datetime
    ) -> None:
        assert read_updated_at(text, NOW) == expected

    def test_a_date_in_the_text_wins_over_the_time_of_day_in_the_title(self) -> None:
        text = "ОНОВЛЕНО, 15:00 оновлено з 15:00, 16.11.2026"

        assert read_updated_at(text, NOW) == datetime(
            2026, 11, 16, 15, 0, tzinfo=TIMEZONE
        )

    def test_a_bare_time_in_brackets_is_a_version_stamp(self) -> None:
        assert read_updated_at("оновлено графік (16:00).", NOW) == datetime(
            2026, 11, 15, 16, 0, tzinfo=TIMEZONE
        )

    def test_no_wording_falls_back_to_the_read_time(self) -> None:
        assert read_updated_at("Прогноз ГПВ", NOW) == NOW


class TestService:
    async def test_the_service_builds_the_schedule_and_the_announcement(
        self, index: str, post: str
    ) -> None:
        http = FakeHttp({SITE.url: index, SITE.url + POST_PATH: post})

        result = await PostsService(http, SITE, lambda: NOW).scrape(Region.KHMELNYTSKYI)

        assert http.urls == [SITE.url, SITE.url + POST_PATH]
        assert result.schedule is not None
        assert result.schedule.region is Region.KHMELNYTSKYI
        assert result.schedule.days[TODAY]["1.1"] == QUEUE_1_1
        assert result.notice is not None
        assert result.notice.kinds == [NoticeKind.SCHEDULED]

    async def test_a_home_page_without_posts_is_a_check_with_no_schedule(self) -> None:
        http = FakeHttp('<a href="/post/about.html"></a>/post/')

        result = await PostsService(http, SITE, lambda: NOW).scrape(Region.KHMELNYTSKYI)

        assert (result.schedule, result.notice) == (None, None)
