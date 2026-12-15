import re
from datetime import date, datetime

import pytest

from app.regions import Region
from app.schedules import SLOTS_PER_DAY
from app.scrapers import (
    UPDATE_PATTERN,
    DayPost,
    ParseError,
    current_posts,
    day_post,
    linked_posts,
    schedule_from_posts,
)
from app.scrapers.posts.methods import (
    intro_text,
    merge_day,
    merge_days,
    remainder_slot,
)
from app.utils.dates import TIMEZONE
from tests.support.constants import NOW, TODAY, TOMORROW
from tests.support.factories import OFF, ON, UNKNOWN

LINK = re.compile(r'href="(/p/(\d+)-x)"')


def post(day: date, hour: int, slots: str = ON, intro: str = "") -> DayPost:
    return DayPost(
        day=day,
        updated_at=datetime(2026, 11, 15, hour, 0, tzinfo=TIMEZONE),
        queues={"1.1": slots * SLOTS_PER_DAY},
        intro=intro,
    )


class TestIntroText:
    def test_is_what_precedes_the_queue_lists(self) -> None:
        text = (
            "ГПВ на 16 листопада. Години відсутності електропостачання: 1.1 10:00-12:00"
        )

        assert intro_text(text) == "ГПВ на 16 листопада."

    def test_a_text_without_queues_is_all_announcement(self) -> None:
        assert intro_text("  Просто   новина ") == "Просто новина"

    def test_a_text_that_starts_with_a_queue_has_no_announcement(self) -> None:
        assert intro_text("1.1 10:00-12:00") == ""


class TestLinkedPosts:
    def test_follows_today_and_tomorrow_once_each(self) -> None:
        index = (
            'href="/p/14-x" href="/p/16-x" href="/p/16-x" href="/p/17-x" href="/p/18-x"'
        )

        assert linked_posts(LINK, index, NOW) == ["/p/16-x", "/p/17-x"]

    def test_tomorrow_rolls_over_the_end_of_the_month(self) -> None:
        index = 'href="/p/30-x" href="/p/1-x" href="/p/2-x"'

        found = linked_posts(
            LINK, index, datetime(2026, 11, 30, 12, 0, tzinfo=TIMEZONE)
        )

        assert found == ["/p/30-x", "/p/1-x"]

    def test_a_page_without_links_gives_none(self) -> None:
        assert linked_posts(LINK, "<html></html>", NOW) == []


class TestDayPost:
    def test_takes_the_day_from_the_heading_and_queues_from_the_body(self) -> None:
        found = day_post("ГПВ на 17 листопада", "Новина 1.1 00:00-01:00", NOW, NOW)

        assert found == DayPost(
            day=TOMORROW,
            updated_at=NOW,
            queues={"1.1": OFF * 2 + ON * 46},
            intro="Новина",
        )

    def test_a_post_without_queues_is_not_a_schedule(self) -> None:
        assert day_post("Новина 16 листопада", "жодного графіка", NOW, NOW) is None

    def test_a_post_without_queues_needs_no_day(self) -> None:
        assert day_post("Новина", "жодного графіка", NOW, NOW) is None

    def test_a_schedule_with_no_day_in_the_heading_is_a_parse_error(self) -> None:
        with pytest.raises(ParseError, match="no day in the heading"):
            day_post("Графік", "1.1 00:00-01:00", NOW, NOW)


def moment(hour: int, minute: int = 0, day: int = 16) -> datetime:
    return datetime(2026, 11, day, hour, minute, tzinfo=TIMEZONE)


def listing(
    updated_at: datetime,
    queues: dict[str, str],
    day: date = TODAY,
    update: bool = False,
    earlier: tuple[DayPost, ...] = (),
) -> DayPost:
    return DayPost(
        day=day,
        updated_at=updated_at,
        queues=queues,
        intro="",
        update=update,
        earlier=earlier,
    )


class TestMergeDays:
    def test_keeps_the_latest_post_of_each_day(self) -> None:
        older, newer, other = post(TODAY, 10), post(TODAY, 20), post(TOMORROW, 8)

        merged = merge_days([newer, older, other])

        assert merged == {TODAY: newer, TOMORROW: other}

    def test_a_post_that_is_not_an_update_replaces_the_older_one_whole(self) -> None:
        full = listing(moment(8), {"1.1": OFF * 48})
        later = listing(moment(12, 15), {"1.1": ON * 48})

        assert merge_day([full, later]).queues == {"1.1": ON * 48}


class TestMergeUpdate:
    def test_hours_before_the_update_come_from_the_older_post(self) -> None:
        full = listing(moment(8), {"1.1": OFF * 48})
        remaining = listing(
            moment(12, 15), {"1.1": ON * 26 + OFF * 2 + ON * 20}, update=True
        )

        merged = merge_day([remaining, full])

        assert merged.queues["1.1"] == OFF * 24 + ON * 2 + OFF * 2 + ON * 20
        assert merged.updated_at == moment(12, 15)

    def test_the_slot_of_the_update_itself_is_already_the_updates(self) -> None:
        full = listing(moment(8), {"1.1": OFF * 48})
        remaining = listing(moment(12, 29), {"1.1": ON * 48}, update=True)

        assert merge_day([full, remaining]).queues["1.1"] == OFF * 24 + ON * 24

    def test_without_an_older_post_the_past_is_unknown_not_power_on(self) -> None:
        remaining = listing(moment(12, 15), {"1.1": OFF * 48}, update=True)

        assert merge_day([remaining]).queues["1.1"] == UNKNOWN * 24 + OFF * 24

    def test_a_queue_missing_from_the_update_has_no_outage_from_then_on(self) -> None:
        full = listing(moment(8), {"1.1": OFF * 48, "2.1": OFF * 48})
        remaining = listing(moment(12, 15), {"1.1": OFF * 48}, update=True)

        merged = merge_day([full, remaining])

        assert merged.queues["2.1"] == OFF * 24 + ON * 24

    def test_a_queue_the_older_post_lacks_is_unknown_before_the_update(self) -> None:
        full = listing(moment(8), {"1.1": OFF * 48})
        remaining = listing(
            moment(12, 15), {"1.1": OFF * 48, "2.1": OFF * 48}, update=True
        )

        assert merge_day([full, remaining]).queues["2.1"] == UNKNOWN * 24 + OFF * 24

    def test_an_update_at_the_start_of_the_day_is_the_whole_day(self) -> None:
        full = listing(moment(23, 0, day=15), {"1.1": OFF * 48}, update=False)
        remaining = listing(moment(0, 10), {"1.1": ON * 48}, update=True)

        assert merge_day([full, remaining]).queues["1.1"] == ON * 48

    def test_an_update_at_the_end_of_the_day_keeps_all_but_the_last_slot(self) -> None:
        full = listing(moment(8), {"1.1": OFF * 48})
        remaining = listing(moment(23, 50), {"1.1": ON * 48}, update=True)

        assert merge_day([full, remaining]).queues["1.1"] == OFF * 47 + ON

    def test_an_update_issued_the_day_before_is_a_whole_list(self) -> None:
        full = listing(moment(8, day=15), {"1.1": OFF * 48})
        ahead = listing(moment(22, day=15), {"1.1": ON * 48}, update=True)

        assert merge_day([full, ahead]).queues["1.1"] == ON * 48

    def test_tomorrows_posts_are_not_touched_by_todays_updates(self) -> None:
        tomorrow = listing(moment(20), {"1.1": ON * 48}, day=TOMORROW, update=True)
        today = listing(moment(12, 15), {"1.1": OFF * 48})

        merged = merge_days([today, tomorrow])

        assert merged[TOMORROW].queues["1.1"] == ON * 48
        assert merged[TODAY].queues["1.1"] == OFF * 48

    def test_updates_stack_on_each_other(self) -> None:
        full = listing(moment(8), {"1.1": OFF * 48})
        first = listing(moment(10), {"1.1": ON * 28 + OFF * 20}, update=True)
        second = listing(moment(15), {"1.1": ON * 48}, update=True)

        merged = merge_day([second, first, full])

        assert merged.queues["1.1"] == OFF * 20 + ON * 8 + OFF * 2 + ON * 18

    def test_versions_of_one_post_are_merged_oldest_first(self) -> None:
        original = listing(moment(8), {"1.1": OFF * 48})
        update = listing(
            moment(12, 15),
            {"1.1": ON * 48},
            update=True,
            earlier=(original,),
        )

        merged = merge_day([update])

        assert merged.queues["1.1"] == OFF * 24 + ON * 24
        assert merged.earlier == ()


class TestRemainderSlot:
    def test_is_the_half_hour_of_the_update(self) -> None:
        assert remainder_slot(listing(moment(17, 19), {}, update=True)) == 34

    def test_a_post_that_is_not_an_update_has_none(self) -> None:
        assert remainder_slot(listing(moment(17, 19), {})) is None


class TestUpdateMarker:
    @pytest.mark.parametrize(
        "heading", ["Оновлено графік на 16 листопада", "ГПВ на 16 листопада (ОНОВЛЕНО)"]
    )
    def test_the_heading_marks_an_update(self, heading: str) -> None:
        found = day_post(heading, "1.1 00:00-01:00", NOW, NOW, UPDATE_PATTERN)

        assert found is not None
        assert found.update

    def test_the_intro_marks_an_update(self) -> None:
        found = day_post(
            "ГПВ на 16 листопада",
            "Оновлення графіка. 1.1 00:00-01:00",
            NOW,
            NOW,
            UPDATE_PATTERN,
        )

        assert found is not None
        assert found.update

    def test_the_whole_day_wording_of_a_first_post_is_not_an_update(self) -> None:
        found = day_post(
            "ГПВ на 16 листопада",
            "16 листопада з 00:00 до 24:00 діють ГПВ. 1.1 00:00-01:00",
            NOW,
            NOW,
            UPDATE_PATTERN,
        )

        assert found is not None
        assert not found.update

    def test_without_a_pattern_nothing_is_an_update(self) -> None:
        found = day_post("Оновлено ГПВ на 16 листопада", "1.1 00:00-01:00", NOW, NOW)

        assert found is not None
        assert not found.update


class TestScheduleFromPosts:
    def test_the_newest_post_of_a_day_is_its_schedule_and_the_latest_is_the_notice(
        self,
    ) -> None:
        posts = [
            post(TODAY, 10, ON, "old"),
            post(TODAY, 20, OFF, "today's update"),
            post(TOMORROW, 22, OFF, "tomorrow"),
        ]

        result = schedule_from_posts(Region.CHERKASY, posts, TODAY)

        assert result.schedule is not None
        assert result.schedule.days[TODAY]["1.1"] == OFF * SLOTS_PER_DAY
        assert set(result.schedule.days) == {TODAY, TOMORROW}
        assert result.schedule.updated_at == posts[2].updated_at
        assert result.notice is not None
        assert result.notice.text == "tomorrow"

    def test_posts_that_are_not_schedules_are_skipped_among_real_ones(self) -> None:
        result = schedule_from_posts(Region.CHERKASY, [None, post(TODAY, 10)], TODAY)

        assert result.schedule is not None
        assert set(result.schedule.days) == {TODAY}

    def test_a_schedule_without_an_announcement_has_no_notice(self) -> None:
        result = schedule_from_posts(
            Region.CHERKASY, [post(TODAY, 10, intro="")], TODAY
        )

        assert result.schedule is not None
        assert result.notice is None

    def test_no_posts_is_a_successful_check_of_a_source_with_nothing(self) -> None:
        result = schedule_from_posts(Region.CHERKASY, [], TODAY)

        assert (result.schedule, result.notice) == (None, None)

    def test_posts_found_but_none_listing_queues_is_a_layout_change(self) -> None:
        with pytest.raises(ParseError, match="none lists queues"):
            schedule_from_posts(Region.CHERKASY, [None, None], TODAY)

    def test_an_invalid_queue_name_in_a_post_is_a_parse_error(self) -> None:
        bad = DayPost(
            day=TODAY, updated_at=NOW, queues={"x": ON * SLOTS_PER_DAY}, intro=""
        )

        with pytest.raises(ParseError, match="invalid schedule"):
            schedule_from_posts(Region.CHERKASY, [bad], TODAY)


class TestCurrentPosts:
    def test_keeps_today_and_tomorrow_and_the_posts_without_queues(self) -> None:
        today, tomorrow = post(TODAY, 1), post(TOMORROW, 2)
        other_month = post(date(2026, 10, 16), 3)

        kept = current_posts([today, None, other_month, tomorrow], NOW)

        assert kept == [today, None, tomorrow]
