from datetime import datetime, timedelta

import pytest

from app.notices import NoticeKind
from app.regions import Region
from app.schedules import QUEUES, SLOTS_PER_DAY, RegionSchedule
from app.scrapers import ParseError
from app.scrapers.zaporizhzhiaoblenergo import ZaporizhzhiaService
from app.scrapers.zaporizhzhiaoblenergo.constants import URL
from app.scrapers.zaporizhzhiaoblenergo.methods import build_result
from app.utils.dates import TIMEZONE
from tests.support.constants import NOW, TODAY, TOMORROW
from tests.support.factories import OFF, ON
from tests.support.fixtures import load_fixture
from tests.support.http import FakeHttp

EVENING = datetime(2026, 11, 16, 18, 30, tzinfo=TIMEZONE)
NEWEST_1_1 = "1.1: 02:30 &#8211; 06:00, 11:30 &#8211; 16:30, 20:30 &#8211; 24:00<br />"


def page() -> str:
    return load_fixture("zaporizhzhia_outage.html")


def schedule_of(html: str, current: datetime = EVENING) -> RegionSchedule:
    result = build_result(html, Region.ZAPORIZHZHIA, current)
    assert result.schedule is not None
    return result.schedule


class TestBuildResult:
    def test_the_real_feed_gives_twelve_queues_for_the_named_day(self) -> None:
        schedule = schedule_of(page())

        assert schedule.region is Region.ZAPORIZHZHIA
        assert list(schedule.days) == [TODAY]
        assert list(schedule.days[TODAY]) == list(QUEUES)
        assert {len(slots) for slots in schedule.days[TODAY].values()} == {
            SLOTS_PER_DAY
        }

    def test_queue_slots_follow_the_sites_wording(self) -> None:
        schedule = schedule_of(page())

        assert schedule.days[TODAY]["1.1"] == (
            ON * 5 + OFF * 7 + ON * 11 + OFF * 10 + ON * 8 + OFF * 7
        )

    def test_the_newest_post_of_a_day_wins_over_older_ones(self) -> None:
        schedule = schedule_of(page())

        # Допис 12:33 не мав вечірнього відключення 3.1, найновіший (16:27) має.
        assert schedule.days[TODAY]["3.1"][33:42] == OFF * 9

    def test_update_time_comes_from_the_newest_heading(self) -> None:
        schedule = schedule_of(page())

        assert schedule.updated_at.isoformat() == "2026-11-16T16:27:00+02:00"

    def test_update_time_later_than_now_belongs_to_the_day_before(self) -> None:
        schedule = schedule_of(page(), NOW)

        assert schedule.updated_at.isoformat() == "2026-11-15T16:27:00+02:00"

    def test_a_post_for_the_next_day_adds_it_to_the_schedule(self) -> None:
        html = page().replace("НА 16 ЛИСТОПАДА", "НА 17 ЛИСТОПАДА", 1)

        schedule = schedule_of(html)

        assert sorted(schedule.days) == [TODAY, TOMORROW]

    def test_queue_without_hours_is_unknown_not_power_on(self) -> None:
        html = page().replace(NEWEST_1_1, "1.1: очікується<br />", 1)

        schedule = schedule_of(html)

        assert "1.1" not in schedule.days[TODAY]
        assert len(schedule.days[TODAY]) == len(QUEUES) - 1

    def test_a_queue_the_post_does_not_mention_has_power(self) -> None:
        html = page().replace(NEWEST_1_1, "", 1)

        schedule = schedule_of(html)

        assert schedule.days[TODAY]["1.1"] == "1" * SLOTS_PER_DAY
        assert len(schedule.days[TODAY]) == len(QUEUES)

    def test_posts_of_past_days_only_give_no_schedule(self) -> None:
        later = EVENING + timedelta(days=4)

        result = build_result(page(), Region.ZAPORIZHZHIA, later)

        assert result.schedule is None

    def test_unaligned_interval_is_a_parse_error(self) -> None:
        html = page().replace("02:30 &#8211; 06:00", "02:10 &#8211; 06:00", 1)

        with pytest.raises(ParseError):
            schedule_of(html)

    def test_posts_without_queues_are_a_parse_error(self) -> None:
        html = (
            '<article id="post-1"><h2>ГПВ НА 16 ЛИСТОПАДА (оновлено 02:12)</h2>'
            '<div class="content"><p>Без черг</p></div></article>'
        )

        with pytest.raises(ParseError, match="none lists queues"):
            schedule_of(html)

    def test_post_without_the_heading_is_a_parse_error(self) -> None:
        html = '<article id="post-1"><div class="content">1.1: 02:30</div></article>'

        with pytest.raises(ParseError, match="layout changed"):
            schedule_of(html)

    def test_the_first_post_of_a_day_has_no_update_time_and_takes_the_read_time(
        self,
    ) -> None:
        html = page().replace("ОНОВЛЕНО ГПВ НА 16", "ОНОВЛЕНО ГПВ НА 15")

        schedule = schedule_of(html)

        assert list(schedule.days) == [TODAY]
        assert schedule.updated_at == EVENING

    def test_an_article_that_is_not_a_post_is_ignored(self) -> None:
        assert "anticor" in page()

        assert list(schedule_of(page()).days) == [TODAY]

    def test_impossible_heading_date_is_a_parse_error(self) -> None:
        html = page().replace("НА 16 ЛИСТОПАДА", "НА 31 ЛИСТОПАДА", 1)

        with pytest.raises(ParseError, match="no day"):
            schedule_of(html)


class TestNotice:
    def test_the_newest_post_is_a_scheduled_and_accident_announcement(self) -> None:
        result = build_result(page(), Region.ZAPORIZHZHIA, EVENING)

        assert result.notice is not None
        assert result.notice.region is Region.ZAPORIZHZHIA
        # Хвіст допису каже про ГАВ/СГАВ: аварійні відключення діють поза графіком.
        assert result.notice.kinds == [NoticeKind.ACCIDENT, NoticeKind.SCHEDULED]
        assert result.notice.text.startswith(
            "За вказівкою НЕК “Укренерго” оновлено ГПВ"
        )

    def test_the_emergency_schedule_warning_at_the_end_of_the_post_is_kept(
        self,
    ) -> None:
        result = build_result(page(), Region.ZAPORIZHZHIA, EVENING)

        assert result.notice is not None
        assert "(ГАВ)" in result.notice.text
        assert "(СГАВ)" in result.notice.text
        assert "1.1:" not in result.notice.text

    def test_a_post_without_the_closing_warning_gives_only_the_intro(self) -> None:
        html = page()
        without_newest = (
            html[: html.index("<article")]
            + html[html.index('<article id="post-393147"') :]
        )

        result = build_result(without_newest, Region.ZAPORIZHZHIA, EVENING)

        assert result.notice is not None
        assert result.notice.text.endswith("оновлено ГПВ на 16 Листопада.")

    def test_a_relative_day_in_the_intro_is_counted_from_the_clock(self) -> None:
        html = page().replace("ГПВ на 16 Листопада.", "ГПВ на завтра.", 1)

        result = build_result(html, Region.ZAPORIZHZHIA, EVENING)

        assert result.notice is not None
        assert result.notice.applies_on == TOMORROW


class TestZaporizhzhiaService:
    async def test_reads_the_feed_into_schedule_and_notice(self) -> None:
        http = FakeHttp(page())

        result = await ZaporizhzhiaService(http, lambda: EVENING).scrape(
            Region.ZAPORIZHZHIA
        )

        assert http.urls == [URL]
        assert result.schedule is not None
        assert list(result.schedule.days) == [TODAY]
        assert result.notice is not None

    async def test_page_without_the_marker_is_rejected_before_parsing(self) -> None:
        http = FakeHttp("<html>Just a moment...</html>")

        with pytest.raises(AssertionError, match="<article"):
            await ZaporizhzhiaService(http, lambda: EVENING).scrape(Region.ZAPORIZHZHIA)
