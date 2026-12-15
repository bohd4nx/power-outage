from datetime import date, datetime, timedelta

import pytest

from app.notices import NoticeKind
from app.regions import Region
from app.scrapers import notice_from
from app.scrapers.vinnytsiaoblenergo import VinnytsiaService
from app.scrapers.vinnytsiaoblenergo.constants import NEWS_URL, NOTICE_SELECTOR, URL
from app.scrapers.vinnytsiaoblenergo.methods import extract_news_notices
from tests.support.constants import NOW, TODAY, TOMORROW
from tests.support.fixtures import load_fixture
from tests.support.http import FakeHttp


def page() -> str:
    return load_fixture("vinnytsiaoblenergo_page.html")


def news() -> str:
    return load_fixture("vinnytsiaoblenergo_news.html")


NO_NEWS = '<div class="views-news__row"></div>'


def site(home: str, listing: str = NO_NEWS, clock: datetime = NOW) -> FakeHttp:
    return FakeHttp({URL: home, f"{NEWS_URL}?_={int(clock.timestamp())}": listing})


class TestBanner:
    def test_real_banner_is_a_scheduled_announcement(self) -> None:
        notice = notice_from(page(), Region.VINNYTSIA, NOTICE_SELECTOR, TODAY)

        assert notice is not None
        assert notice.region is Region.VINNYTSIA
        assert notice.kinds == [NoticeKind.SCHEDULED]
        assert "запроваджені графіки погодинних відключень" in notice.text
        assert notice.text.endswith("Прогнозований період: 06:00-23:59")

    def test_the_hidden_banner_title_is_not_part_of_the_text(self) -> None:
        notice = notice_from(page(), Region.VINNYTSIA, NOTICE_SELECTOR, TODAY)

        assert notice is not None
        assert "Стан енергосистеми" not in notice.text

    def test_banner_about_a_strike_only_has_no_announcement(self) -> None:
        html = (
            '<div class="accident-info-block__container"><div class="popup-info">'
            "Внаслідок ворожої атаки пошкоджено енергетичні об'єкти. "
            "Роботи з відновлення тривають.</div></div>"
        )

        assert notice_from(html, Region.VINNYTSIA, NOTICE_SELECTOR, TODAY) is None

    def test_page_without_the_banner_has_no_announcement(self) -> None:
        html = '<div class="voe-header"></div>'

        assert notice_from(html, Region.VINNYTSIA, NOTICE_SELECTOR, TODAY) is None

    def test_empty_banner_has_no_announcement(self) -> None:
        html = (
            '<div class="accident-info-block__container">'
            '<div class="popup-info">  </div></div>'
        )

        assert notice_from(html, Region.VINNYTSIA, NOTICE_SELECTOR, TODAY) is None


class TestVinnytsiaService:
    async def test_gives_an_announcement_and_no_schedule(self) -> None:
        http = site(page())

        result = await VinnytsiaService(http, lambda: NOW).scrape(Region.VINNYTSIA)

        assert http.urls == [URL, f"{NEWS_URL}?_={int(NOW.timestamp())}"]
        assert result.schedule is None
        assert result.notice is not None
        assert result.notice.kinds == [NoticeKind.SCHEDULED]

    async def test_page_without_the_banner_is_a_successful_empty_check(self) -> None:
        http = site('<div class="voe-header"></div>')

        result = await VinnytsiaService(http, lambda: NOW).scrape(Region.VINNYTSIA)

        assert (result.schedule, result.notice) == (None, None)

    async def test_waf_page_without_the_header_marker_is_rejected(self) -> None:
        http = site("<html>Just a moment...</html>")

        with pytest.raises(AssertionError, match="voe-header"):
            await VinnytsiaService(http, lambda: NOW).scrape(Region.VINNYTSIA)

    async def test_waf_page_instead_of_the_news_is_rejected(self) -> None:
        http = site(page(), "<html>Just a moment...</html>")

        with pytest.raises(AssertionError, match="views-news__row"):
            await VinnytsiaService(http, lambda: NOW).scrape(Region.VINNYTSIA)

    async def test_the_dated_news_wins_over_the_banner_without_a_date(self) -> None:
        http = site(page(), news())

        result = await VinnytsiaService(http, lambda: NOW).scrape(Region.VINNYTSIA)

        assert result.notice is not None
        assert result.notice.applies_on == TOMORROW
        assert result.notice.text.startswith("Введення ГПВ.")

    async def test_the_banner_stays_when_the_news_have_no_regime(self) -> None:
        http = site(page(), NO_NEWS)

        result = await VinnytsiaService(http, lambda: NOW).scrape(Region.VINNYTSIA)

        assert result.notice is not None
        assert result.notice.applies_on is None


class TestNewsNotices:
    def test_the_news_about_a_regime_become_announcements_newest_first(self) -> None:
        found = extract_news_notices(news(), Region.VINNYTSIA, NOW)

        assert [notice.text.split(".")[0] for notice in found] == [
            "Введення ГПВ",
            "Запровадження ГОП",
            "Зміни по ГПВ",
            "Введення ГПВ",
        ]
        assert {notice.kinds[0] for notice in found} == {NoticeKind.SCHEDULED}

    def test_the_power_limit_news_gets_its_day_from_the_text(self) -> None:
        found = extract_news_notices(news(), Region.VINNYTSIA, NOW)

        assert found[1].applies_on == TOMORROW

    def test_news_about_a_day_that_has_passed_is_dropped(self) -> None:
        later = NOW + timedelta(days=1)

        found = extract_news_notices(news(), Region.VINNYTSIA, later)

        assert [notice.applies_on for notice in found] == [TOMORROW, TOMORROW]

    def test_news_that_is_not_about_a_regime_is_dropped(self) -> None:
        found = extract_news_notices(news(), Region.VINNYTSIA, NOW)

        assert not any("охоронних" in notice.text for notice in found)

    def test_a_listing_without_rows_has_no_announcements(self) -> None:
        assert extract_news_notices("<div></div>", Region.VINNYTSIA, NOW) == []


class TestNoticeDay:
    @pytest.mark.parametrize(
        ("clock", "expected"),
        [
            pytest.param(NOW, TOMORROW, id="now"),
            pytest.param(
                NOW + timedelta(days=1), TOMORROW + timedelta(days=1), id="a-day-later"
            ),
        ],
    )
    async def test_a_relative_day_in_the_banner_is_counted_from_the_clock(
        self, clock: datetime, expected: date
    ) -> None:
        html = (
            '<div class="voe-header"></div>'
            '<div class="accident-info-block__container">'
            '<div class="popup-info">Відключення завтра</div></div>'
        )

        result = await VinnytsiaService(site(html, clock=clock), lambda: clock).scrape(
            Region.VINNYTSIA
        )

        assert result.notice is not None
        assert result.notice.applies_on == expected
