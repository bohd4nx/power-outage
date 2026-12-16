from datetime import UTC, date, datetime, timedelta

import pytest

from app.utils.dates import (
    TIMEZONE,
    find_day,
    kyiv_date,
    nearest_year,
    next_cycle_delay,
    now,
    start_of_day,
    time_of_day_stamp,
    today_and_tomorrow,
)
from tests.support.constants import NOW, TODAY, TOMORROW


class TestNow:
    def test_now_is_aware_in_kyiv_time(self) -> None:
        assert now().tzinfo is TIMEZONE


class TestKyivDate:
    @pytest.mark.parametrize(
        ("moment", "expected"),
        [
            pytest.param(
                datetime(2026, 11, 16, 21, 59, tzinfo=UTC),
                TODAY,
                id="winter-before-midnight",
            ),
            pytest.param(
                datetime(2026, 11, 16, 22, 0, tzinfo=UTC),
                TOMORROW,
                id="winter-midnight",
            ),
            pytest.param(
                datetime(2026, 6, 30, 21, 0, tzinfo=UTC),
                date(2026, 7, 1),
                id="summer-midnight",
            ),
        ],
    )
    def test_the_date_is_taken_in_kyiv_not_in_the_given_zone(
        self, moment: datetime, expected: date
    ) -> None:
        assert kyiv_date(moment) == expected


class TestStartOfDay:
    def test_it_is_kyiv_midnight(self) -> None:
        assert start_of_day(TODAY) == datetime(2026, 11, 16, 0, 0, tzinfo=TIMEZONE)

    def test_the_offset_follows_daylight_saving_time(self) -> None:
        winter = start_of_day(date(2026, 3, 28))
        summer = start_of_day(date(2026, 3, 30))

        assert (winter.utcoffset(), summer.utcoffset()) == (
            timedelta(hours=2),
            timedelta(hours=3),
        )


class TestTodayAndTomorrow:
    def test_tomorrow_follows_today(self) -> None:
        assert today_and_tomorrow(TODAY) == (TODAY, TOMORROW)

    def test_tomorrow_rolls_over_the_year(self) -> None:
        assert today_and_tomorrow(date(2026, 12, 31)) == (
            date(2026, 12, 31),
            date(2027, 1, 1),
        )

    def test_tomorrow_includes_the_leap_day(self) -> None:
        assert today_and_tomorrow(date(2028, 2, 28))[1] == date(2028, 2, 29)


class TestTimeOfDayStamp:
    @pytest.mark.parametrize(
        ("hour", "minute", "expected"),
        [
            pytest.param(
                2,
                30,
                datetime(2026, 11, 16, 2, 30, tzinfo=TIMEZONE),
                id="earlier-today",
            ),
            pytest.param(3, 0, NOW, id="the-current-minute"),
            pytest.param(
                3, 1, datetime(2026, 11, 15, 3, 1, tzinfo=TIMEZONE), id="a-minute-ahead"
            ),
            pytest.param(
                23, 0, datetime(2026, 11, 15, 23, 0, tzinfo=TIMEZONE), id="late-evening"
            ),
        ],
    )
    def test_the_latest_moment_that_is_not_in_the_future(
        self, hour: int, minute: int, expected: datetime
    ) -> None:
        assert time_of_day_stamp(hour, minute, NOW) == expected

    def test_seconds_of_the_current_moment_are_dropped(self) -> None:
        current = NOW.replace(second=40, microsecond=5)

        assert time_of_day_stamp(3, 0, current) == NOW

    def test_the_previous_night_crosses_the_month_boundary(self) -> None:
        current = datetime(2026, 12, 1, 0, 10, tzinfo=TIMEZONE)

        assert time_of_day_stamp(23, 0, current) == datetime(
            2026, 11, 30, 23, 0, tzinfo=TIMEZONE
        )


class TestNearestYear:
    @pytest.mark.parametrize(
        ("day", "month", "current", "expected"),
        [
            pytest.param(16, 11, date(2026, 11, 16), date(2026, 11, 16), id="same-day"),
            pytest.param(2, 1, date(2026, 12, 30), date(2027, 1, 2), id="next-year"),
            pytest.param(
                29, 12, date(2027, 1, 2), date(2026, 12, 29), id="previous-year"
            ),
            pytest.param(
                29, 2, date(2027, 11, 1), date(2028, 2, 29), id="leap-day-ahead"
            ),
            pytest.param(
                29, 2, date(2028, 3, 5), date(2028, 2, 29), id="leap-day-this-year"
            ),
            pytest.param(29, 2, date(2026, 11, 1), None, id="no-leap-day-nearby"),
            pytest.param(31, 4, date(2026, 4, 1), None, id="month-has-no-such-day"),
        ],
    )
    def test_it_is_the_year_that_puts_the_date_closest_to_the_current_day(
        self, day: int, month: int, current: date, expected: date | None
    ) -> None:
        assert nearest_year(day, month, current) == expected


class TestFindDay:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            pytest.param("За наказом 16.11 діють відключення", TODAY, id="dd.mm"),
            pytest.param("Графік на 7.12", date(2026, 12, 7), id="single-digit-day"),
            pytest.param("Графік на 17.11.2026", TOMORROW, id="dd.mm.yyyy"),
            pytest.param(
                "Графік на 17.11.2030", date(2030, 11, 17), id="explicit-year-wins"
            ),
            pytest.param("Відключення 17 листопада", TOMORROW, id="day-and-month-name"),
            pytest.param(
                "ВІДКЛЮЧЕННЯ 17 ЛИСТОПАДА", TOMORROW, id="month-name-ignores-case"
            ),
            pytest.param("17   січня", date(2027, 1, 17), id="month-name-next-year"),
            pytest.param("Сьогодні діють відключення", TODAY, id="today-word"),
            pytest.param("Завтра діють відключення", TOMORROW, id="tomorrow-word"),
            pytest.param("16.11 і завтра", TODAY, id="date-wins-over-word"),
            pytest.param(
                "17 листопада, сьогодні", TOMORROW, id="month-name-wins-over-word"
            ),
        ],
    )
    def test_it_names_the_day_the_text_speaks_about(
        self, text: str, expected: date
    ) -> None:
        assert find_day(text, TODAY) == expected

    @pytest.mark.parametrize(
        "text",
        [
            pytest.param("Діють стабілізаційні відключення", id="no-day"),
            pytest.param("Оновлено о 00:00", id="time-is-not-a-date"),
            pytest.param("Потужність 3.50 МВт", id="magnitude-is-not-a-date"),
            pytest.param("Дата 31.02.2026", id="impossible-explicit-date"),
            pytest.param("Дата 31.02", id="impossible-date-without-year"),
            pytest.param("Дата 16.13", id="impossible-month"),
            pytest.param("", id="empty"),
        ],
    )
    def test_it_finds_nothing_when_no_day_is_named(self, text: str) -> None:
        assert find_day(text, TODAY) is None


class TestNextCycleDelay:
    def test_it_is_the_rest_of_the_interval(self) -> None:
        started = datetime(2026, 11, 16, 12, 0, tzinfo=TIMEZONE)
        current = started + timedelta(seconds=100)

        assert next_cycle_delay(900, started, current) == 800

    def test_it_is_cut_at_the_moment_just_after_kyiv_midnight(self) -> None:
        started = datetime(2026, 11, 16, 23, 50, tzinfo=TIMEZONE)

        assert next_cycle_delay(900, started, started) == 630

    def test_a_cycle_that_started_after_midnight_waits_the_full_interval(self) -> None:
        started = datetime(2026, 11, 17, 0, 5, tzinfo=TIMEZONE)

        assert next_cycle_delay(900, started, started) == 900

    def test_a_slow_cycle_does_not_wait_at_all(self) -> None:
        started = datetime(2026, 11, 16, 12, 0, tzinfo=TIMEZONE)
        current = started + timedelta(seconds=2000)

        assert next_cycle_delay(900, started, current) == 0.0

    def test_midnight_is_taken_in_kyiv_when_the_start_is_given_in_utc(self) -> None:
        started = datetime(2026, 11, 16, 21, 50, tzinfo=UTC)

        assert next_cycle_delay(900, started, started) == 630

    def test_midnight_is_still_midnight_on_the_day_summer_time_ends(self) -> None:
        started = datetime(2026, 10, 24, 23, 50, tzinfo=TIMEZONE)

        assert next_cycle_delay(900, started, started) == 630

    def test_the_short_interval_wins_on_the_day_summer_time_ends(self) -> None:
        started = datetime(2026, 10, 25, 3, 30, tzinfo=TIMEZONE)

        assert next_cycle_delay(900, started, started) == 900
