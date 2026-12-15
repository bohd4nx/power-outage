import json
from datetime import date, datetime

import pytest

from app.notices import NoticeKind
from app.regions import Region
from app.scrapers import ParseError
from app.scrapers.sumyoblenergo import SumyService
from app.scrapers.sumyoblenergo.constants import URL
from app.scrapers.sumyoblenergo.methods import extract_notice
from app.utils.dates import TIMEZONE
from tests.support.constants import NOW
from tests.support.fixtures import load_fixture
from tests.support.http import FakeHttp


def feed(*items: dict[str, object]) -> str:
    return json.dumps({"data": {"data": list(items)}})


def item(
    title: str, category: str, created: str, content: str = "<p>Текст.</p>"
) -> dict[str, object]:
    return {
        "title": title,
        "categories": [{"name": category}],
        "content": {"content": content},
        "createdAt": created,
    }


class TestExtractNotice:
    def test_the_emergency_schedule_in_force_outranks_the_newer_schedule_news(
        self,
    ) -> None:
        notice = extract_notice(
            load_fixture("sumyoblenergo_news.json"), Region.SUMY, NOW
        )

        assert notice is not None
        assert notice.region is Region.SUMY
        assert notice.kinds == [NoticeKind.ACCIDENT]
        assert notice.text.startswith("На Сумщині введені графіки аварійних")

    def test_without_the_emergency_news_the_newest_schedule_news_is_the_one(
        self,
    ) -> None:
        news = json.loads(load_fixture("sumyoblenergo_news.json"))
        news["data"]["data"] = [
            entry
            for entry in news["data"]["data"]
            if entry["categories"][0]["name"] == "ГПВ"
        ]

        notice = extract_notice(json.dumps(news), Region.SUMY, NOW)

        assert notice is not None
        assert notice.kinds == [NoticeKind.SCHEDULED]
        assert notice.text.startswith("Зміни в застосуванні ГПВ на Сумщині.")

    def test_an_emergency_schedule_older_than_half_a_day_no_longer_counts(
        self,
    ) -> None:
        later = datetime(2026, 11, 16, 6, 0, tzinfo=TIMEZONE)

        notice = extract_notice(
            load_fixture("sumyoblenergo_news.json"), Region.SUMY, later
        )

        assert notice is not None
        assert notice.kinds == [NoticeKind.SCHEDULED]

    def test_a_cancelled_emergency_schedule_is_not_an_announcement(self) -> None:
        news = feed(
            item(
                "На Сумщині введені графіки аварійних відключень",
                "Знеструмлення",
                "2026-11-15T22:00:00Z",
                "<p>ГАВ скасовані.</p>",
            ),
        )

        assert extract_notice(news, Region.SUMY, NOW) is None

    def test_title_and_html_body_are_joined_as_plain_text(self) -> None:
        news = feed(
            item(
                "Заголовок ГПВ",
                "ГПВ",
                "2026-11-16T00:00:00Z",
                "<p>Перший <b>рядок</b></p><p>Другий</p>",
            )
        )

        notice = extract_notice(news, Region.SUMY, NOW)

        assert notice is not None
        assert notice.text == "Заголовок ГПВ. Перший рядок Другий"

    def test_date_written_with_dashes_is_the_day_it_applies_to(self) -> None:
        news = feed(
            item("ГПВ на 16-11-2026", "ГПВ", "2026-11-15T20:56:30Z"),
        )

        notice = extract_notice(news, Region.SUMY, NOW)

        assert notice is not None
        assert notice.text.startswith("ГПВ на 16.11.2026.")
        assert notice.applies_on == date(2026, 11, 16)

    def test_no_space_is_left_before_punctuation_after_inline_markup(self) -> None:
        news = feed(
            item(
                "ГПВ",
                "ГПВ",
                "2026-11-15T20:56:30Z",
                "<p>Завтра, <strong>17-11-2026</strong>, діятимуть графіки.</p>",
            )
        )

        notice = extract_notice(news, Region.SUMY, NOW)

        assert notice is not None
        assert "Завтра, 17.11.2026, діятимуть графіки." in notice.text

    def test_news_of_both_outage_categories_is_read(self) -> None:
        news = feed(item("Аварія, ГАВ", "Знеструмлення", "2026-11-16T00:00:00Z"))

        notice = extract_notice(news, Region.SUMY, NOW)

        assert notice is not None
        assert notice.text.startswith("Аварія, ГАВ.")

    def test_news_of_another_category_is_not_an_announcement(self) -> None:
        news = feed(item("Донорська акція", "Новини", "2026-11-16T00:00:00Z"))

        assert extract_notice(news, Region.SUMY, NOW) is None

    def test_newest_outage_post_wins_regardless_of_position(self) -> None:
        news = feed(
            item("Старе ГАВ", "Знеструмлення", "2026-11-15T10:00:00Z"),
            item("Нове ГАВ", "Знеструмлення", "2026-11-16T00:30:00Z"),
            item("Найновіше, але не про світло", "Новини", "2026-11-16T01:00:00Z"),
        )

        notice = extract_notice(news, Region.SUMY, NOW)

        assert notice is not None
        assert notice.text.startswith("Нове ГАВ.")

    @pytest.mark.parametrize(
        ("current", "expected"),
        [
            pytest.param(
                datetime(2026, 11, 17, 10, 56, tzinfo=TIMEZONE), True, id="just-inside"
            ),
            pytest.param(
                datetime(2026, 11, 17, 10, 57, tzinfo=TIMEZONE),
                False,
                id="just-outside",
            ),
        ],
    )
    def test_post_stays_current_for_thirty_six_hours(
        self, current: datetime, expected: bool
    ) -> None:
        news = feed(item("Графіки ГПВ", "ГПВ", "2026-11-15T20:56:30Z"))

        notice = extract_notice(news, Region.SUMY, current)

        assert (notice is not None) is expected

    def test_restoration_post_does_not_hide_the_newer_accident_schedule_post(
        self,
    ) -> None:
        current = datetime(2026, 11, 16, 12, 0, tzinfo=TIMEZONE)

        notice = extract_notice(
            load_fixture("sumyoblenergo_news_gav.json"), Region.SUMY, current
        )

        assert notice is not None
        assert notice.kinds == [NoticeKind.ACCIDENT]
        assert notice.text.startswith("На Сумщині введені графіки аварійних відключень")

    def test_newer_restoration_post_alone_is_not_an_announcement(self) -> None:
        news = feed(
            item(
                "Роботи з відновлення електропостачання тривають",
                "Знеструмлення",
                "2026-11-16T07:54:50Z",
                "<p>Наслідки попередніх атак на енергетичну інфраструктуру.</p>",
            )
        )

        assert extract_notice(news, Region.SUMY, NOW) is None

    def test_news_without_an_outage_regime_is_skipped_for_an_older_one(self) -> None:
        news = feed(
            item("Новина про щось", "Знеструмлення", "2026-11-16T05:00:00Z"),
            item("Діють ГПВ", "ГПВ", "2026-11-16T01:00:00Z"),
        )

        notice = extract_notice(news, Region.SUMY, NOW)

        assert notice is not None
        assert notice.text.startswith("Діють ГПВ.")

    def test_relative_day_counts_from_the_day_the_post_was_published(self) -> None:
        news = feed(item("Графіки ГПВ завтра", "ГПВ", "2026-11-16T20:00:00Z"))
        current = datetime(2026, 11, 17, 6, 0, tzinfo=TIMEZONE)

        notice = extract_notice(news, Region.SUMY, current)

        assert notice is not None
        assert notice.applies_on == date(2026, 11, 17)

    def test_post_about_a_past_day_is_no_longer_an_announcement(self) -> None:
        news = feed(item("ГПВ на 16-11-2026", "ГПВ", "2026-11-15T20:56:30Z"))
        current = datetime(2026, 11, 17, 2, 0, tzinfo=TIMEZONE)

        assert extract_notice(news, Region.SUMY, current) is None

    def test_empty_feed_has_no_announcement(self) -> None:
        assert extract_notice(feed(), Region.SUMY, NOW) is None

    @pytest.mark.parametrize(
        "text",
        [
            pytest.param("not json", id="not-json"),
            pytest.param("[]", id="array"),
            pytest.param('{"data": {}}', id="no-items"),
            pytest.param(feed({"title": "x"}), id="item-without-fields"),
            pytest.param(
                feed(item("x", "ГПВ", "not a date")), id="unreadable-timestamp"
            ),
        ],
    )
    def test_unexpected_feed_is_a_parse_error(self, text: str) -> None:
        with pytest.raises(ParseError, match="Sumy news"):
            extract_notice(text, Region.SUMY, NOW)


class TestSumyService:
    async def test_gives_an_announcement_and_no_schedule(self) -> None:
        http = FakeHttp({URL: load_fixture("sumyoblenergo_news.json")})

        result = await SumyService(http, lambda: NOW).scrape(Region.SUMY)

        assert http.urls == [URL]
        assert result.schedule is None
        assert result.notice is not None
        assert result.notice.kinds == [NoticeKind.ACCIDENT]

    async def test_feed_without_current_outage_news_is_a_successful_empty_check(
        self,
    ) -> None:
        http = FakeHttp({URL: feed()})

        result = await SumyService(http, lambda: NOW).scrape(Region.SUMY)

        assert (result.schedule, result.notice) == (None, None)

    async def test_blocked_page_instead_of_json_never_reaches_the_parser(self) -> None:
        http = FakeHttp({URL: "<html>Just a moment...</html>"})

        with pytest.raises(AssertionError, match="not JSON"):
            await SumyService(http, lambda: NOW).scrape(Region.SUMY)
