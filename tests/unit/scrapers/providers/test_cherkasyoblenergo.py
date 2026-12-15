import json
from datetime import date, datetime

import pytest

from app.notices import NoticeKind
from app.regions import Region
from app.schedules import QUEUES
from app.scrapers import ParseError, ScrapeResult
from app.scrapers.cherkasyoblenergo import CherkasyService
from app.scrapers.cherkasyoblenergo.constants import API_URL, LIST_URL
from app.scrapers.cherkasyoblenergo.methods import find_slugs, parse_post
from app.utils.dates import TIMEZONE
from tests.support.constants import NOW, TODAY
from tests.support.factories import day_slots
from tests.support.fixtures import load_fixture
from tests.support.http import FakeHttp

SLUG_16 = "hrafik-pohodynnykh-vidklyuchen-hpv-na-16-lystopada"
SLUG_15 = "hrafik-pohodynnykh-vidklyuchen-hpv-na-15-lystopada"
UPDATE_15 = "onovleno-hrafik-pohodynnykh-vidklyuchen-hpv-na-15-lystopada"
URL_16 = f"{API_URL}/{SLUG_16}?lang=uk"
URL_15 = f"{API_URL}/{SLUG_15}?lang=uk"
URL_UPDATE_15 = f"{API_URL}/{UPDATE_15}?lang=uk"
HOP = (
    "dlya-promyslovosti-ta-biznesu-cherkaskoyi-oblasti-{}-lystopada-"
    "diyatymut-hrafiky-obmezhennya-potuzhnosti-hop"
)
TITLE_HAV = "Застосовані графіки аварійних відключень (ГАВ)"
TITLE_HOP = (
    "Для промисловості 17 листопада діятимуть графіки обмеження потужності (ГОП)"
)
HOP_URL = f"{API_URL}/{HOP}?lang=uk"
# 1.1: 00-02, 08-10, 14-16, 18-20
QUEUE_1_1 = (
    "2" * 4 + "1" * 12 + "2" * 4 + "1" * 8 + "2" * 4 + "1" * 4 + "2" * 4 + "1" * 8
)

AFTERNOON_15 = datetime(2026, 11, 15, 18, 0, tzinfo=TIMEZONE)


@pytest.fixture
def posts() -> str:
    return load_fixture("cherkasyoblenergo_posts.json")


@pytest.fixture
def hop() -> str:
    return load_fixture("cherkasyoblenergo_hop.json")


@pytest.fixture
def post() -> str:
    return load_fixture("cherkasyoblenergo_post.json")


def listing(
    *slugs: str, title: str = "Графік", published: str = "2026-11-15T20:58:00"
) -> str:
    return json.dumps(
        {
            "data": {
                "content": [
                    {"slug": slug, "title": title, "publishedAt": published}
                    for slug in slugs
                ]
            }
        }
    )


def article(title: str, content: str, published: str) -> str:
    return json.dumps(
        {"data": {"title": title, "content": content, "publishedAt": published}}
    )


class TestFindSlugs:
    def test_the_list_gives_the_post_for_today_and_not_the_other_news(
        self, posts: str
    ) -> None:
        assert find_slugs(posts, NOW) == [SLUG_16]

    def test_the_evening_before_the_posts_and_updates_of_today_and_tomorrow_are_found(
        self, posts: str
    ) -> None:
        assert set(find_slugs(posts, AFTERNOON_15)) == {SLUG_16, SLUG_15, UPDATE_15}

    def test_a_post_of_another_month_with_the_same_day_number_is_found_too(
        self,
    ) -> None:
        text = listing("hrafik-pohodynnykh-vidklyuchen-hpv-na-16-hrudnia")

        assert find_slugs(text, NOW) == [
            "hrafik-pohodynnykh-vidklyuchen-hpv-na-16-hrudnia"
        ]

    def test_a_slug_met_twice_is_found_once(self) -> None:
        assert find_slugs(listing(SLUG_16, SLUG_16), NOW) == [SLUG_16]

    @pytest.mark.parametrize(
        "text",
        ["not json", "[]", '{"data": {}}', '{"data": {"content": [{}]}}'],
        ids=["text", "list", "no-content", "no-slug"],
    )
    def test_an_unexpected_list_is_a_parse_error(self, text: str) -> None:
        with pytest.raises(ParseError, match="unexpected Cherkasy posts format"):
            find_slugs(text, NOW)


class TestParsePost:
    def test_the_real_post_gives_twelve_sub_queues_for_the_day(self, post: str) -> None:
        parsed = parse_post(post, NOW)

        assert parsed is not None
        assert parsed.day == TODAY
        assert list(parsed.queues) == list(QUEUES)
        assert parsed.queues["1.1"] == QUEUE_1_1

    def test_the_post_is_stamped_with_its_publication_time(self, post: str) -> None:
        parsed = parse_post(post, NOW)

        assert parsed is not None
        assert parsed.updated_at == datetime(2026, 11, 15, 20, 58, tzinfo=TIMEZONE)

    def test_the_announcement_is_the_text_before_the_queues(self, post: str) -> None:
        parsed = parse_post(post, NOW)

        assert parsed is not None
        assert parsed.intro.startswith("Через постійні ворожі обстріли")
        assert "Години відсутності" not in parsed.intro

    def test_a_post_that_lists_no_queues_is_not_a_schedule(self) -> None:
        text = article("Новина на 16 листопада", "Без графіка", "2026-11-15T20:58:00")

        assert parse_post(text, NOW) is None

    @pytest.mark.parametrize(
        "text",
        ["not json", "[]", '{"data": {"title": "x"}}'],
        ids=["text", "list", "no-content"],
    )
    def test_an_unexpected_post_is_a_parse_error(self, text: str) -> None:
        with pytest.raises(ParseError, match="unexpected Cherkasy post format"):
            parse_post(text, NOW)

    def test_an_unreadable_publication_time_is_a_parse_error(self, post: str) -> None:
        with pytest.raises(ParseError, match="unexpected Cherkasy post format"):
            parse_post(post.replace("2026-11-15T20:58:00", "вчора"), NOW)


class TestService:
    async def test_the_service_builds_the_schedule_and_the_announcement(
        self, posts: str, post: str, hop: str
    ) -> None:
        http = FakeHttp(
            {LIST_URL: posts, URL_16: post, HOP_URL.format(16): hop},
        )

        result = await CherkasyService(http, lambda: NOW).scrape(Region.CHERKASY)

        assert sorted(http.urls) == sorted([LIST_URL, URL_16, HOP_URL.format(16)])
        assert result.schedule is not None
        assert result.schedule.region is Region.CHERKASY
        assert result.schedule.days[TODAY]["1.1"] == QUEUE_1_1
        assert result.notice is not None
        assert result.notice.kinds == [NoticeKind.SCHEDULED]

    async def test_the_newest_of_several_posts_for_a_day_wins(self, post: str) -> None:
        update = post.replace("2026-11-15T20:58:00", "2026-11-15T23:30:00")
        update = update.replace("00</span>", "10</span>", 1).replace(
            ":00 - 02:00", ":00 - 12:00", 1
        )
        http = FakeHttp(
            {
                LIST_URL: listing(SLUG_16, "onovleno-" + SLUG_16),
                URL_16: post,
                f"{API_URL}/onovleno-{SLUG_16}?lang=uk": update,
            }
        )

        result = await CherkasyService(http, lambda: NOW).scrape(Region.CHERKASY)

        assert result.schedule is not None
        assert result.schedule.days[TODAY]["1.1"] != QUEUE_1_1
        assert result.schedule.updated_at == datetime(
            2026, 11, 15, 23, 30, tzinfo=TIMEZONE
        )

    async def test_a_list_without_posts_is_a_check_with_no_schedule(self) -> None:
        http = FakeHttp(listing("about"))

        result = await CherkasyService(http, lambda: NOW).scrape(Region.CHERKASY)

        assert (result.schedule, result.notice) == (None, None)

    async def test_posts_that_list_no_queues_are_a_layout_change(self) -> None:
        text = article("Новина на 16 листопада", "Без графіка", "2026-11-15T20:58:00")
        http = FakeHttp({LIST_URL: listing(SLUG_16), URL_16: text})

        with pytest.raises(ParseError, match="none lists queues"):
            await CherkasyService(http, lambda: NOW).scrape(Region.CHERKASY)


class TestUpdate:
    async def scrape(self, posts: str, *, with_full_post: bool = True) -> ScrapeResult:
        pages = {
            LIST_URL: posts,
            URL_UPDATE_15: load_fixture("cherkasyoblenergo_update.json"),
            URL_16: load_fixture("cherkasyoblenergo_post.json"),
            HOP_URL.format(15): load_fixture("cherkasyoblenergo_hop.json"),
        }
        if with_full_post:
            pages[URL_15] = load_fixture("cherkasyoblenergo_post_15.json")
        else:
            pages[LIST_URL] = posts.replace(f'"{SLUG_15}"', '"gone"')
        http = FakeHttp(pages)
        return await CherkasyService(http, lambda: AFTERNOON_15).scrape(Region.CHERKASY)

    def test_the_update_is_marked_and_stamped_with_its_publication(self) -> None:
        parsed = parse_post(load_fixture("cherkasyoblenergo_update.json"), NOW)

        assert parsed is not None
        assert parsed.update
        assert parsed.updated_at == datetime(2026, 11, 15, 17, 19, tzinfo=TIMEZONE)

    def test_a_first_post_of_the_day_is_not_marked_as_an_update(
        self, post: str
    ) -> None:
        parsed = parse_post(post, NOW)

        assert parsed is not None
        assert not parsed.update

    async def test_the_hours_before_the_update_come_from_the_full_post(
        self, posts: str
    ) -> None:
        result = await self.scrape(posts)

        assert result.schedule is not None
        day = result.schedule.days[date(2026, 11, 15)]
        assert day["1.1"] == day_slots((8, 10), (18, 21))
        assert day["2.1"] == day_slots((14, 16), (19, 21))
        assert day["3.1"] == day_slots((8, 10), (16, 18), (20, 23))

    async def test_the_update_alone_leaves_the_past_unknown(self, posts: str) -> None:
        result = await self.scrape(posts, with_full_post=False)

        assert result.schedule is not None
        day = result.schedule.days[date(2026, 11, 15)]
        assert day["1.1"] == "0" * 34 + day_slots((18, 21))[34:]

    async def test_a_post_for_tomorrow_is_not_changed_by_todays_update(
        self, posts: str
    ) -> None:
        result = await self.scrape(posts)

        assert result.schedule is not None
        assert result.schedule.days[TODAY]["1.1"] == QUEUE_1_1


class TestAlerts:
    def alert(self, title: str, content: str, published: str) -> str:
        return article(title, content, published)

    def feed(self, title: str, published: str, slug: str = "alert") -> str:
        return listing(slug, title=title, published=published)

    async def scrape(
        self, list_text: str, pages: dict[str, str], clock: datetime
    ) -> ScrapeResult:
        http = FakeHttp({LIST_URL: list_text, **pages})
        return await CherkasyService(http, lambda: clock).scrape(Region.CHERKASY)

    async def test_an_emergency_schedule_post_is_the_announcement(self) -> None:
        text = self.feed(
            TITLE_HAV,
            "2026-11-15T22:00:00",
        )
        pages = {
            f"{API_URL}/alert?lang=uk": self.alert(
                TITLE_HAV,
                "З 13:29 застосовані графіки аварійних відключень (ГАВ).",
                "2026-11-15T22:00:00",
            )
        }

        result = await self.scrape(text, pages, NOW)

        assert result.schedule is None
        assert result.notice is not None
        assert result.notice.kinds == [NoticeKind.ACCIDENT]

    async def test_it_outranks_the_schedule_announcement(
        self, posts: str, post: str, hop: str
    ) -> None:
        both = json.loads(posts)
        both["data"]["content"].append(
            {
                "slug": "alert",
                "title": TITLE_HAV,
                "publishedAt": "2026-11-15T23:00:00",
            }
        )
        pages = {
            URL_16: post,
            HOP_URL.format(16): hop,
            f"{API_URL}/alert?lang=uk": self.alert(
                TITLE_HAV,
                "Застосовані графіки аварійних відключень (ГАВ).",
                "2026-11-15T23:00:00",
            ),
        }

        result = await self.scrape(json.dumps(both), pages, NOW)

        assert result.schedule is not None
        assert result.notice is not None
        assert result.notice.kinds == [NoticeKind.ACCIDENT]

    async def test_the_power_limit_post_of_tomorrow_is_announced_before_its_schedule(
        self, hop: str
    ) -> None:
        evening = datetime(2026, 11, 16, 23, 0, tzinfo=TIMEZONE)
        text = self.feed(
            TITLE_HOP,
            "2026-11-16T22:31:00",
        )
        pages = {
            f"{API_URL}/alert?lang=uk": self.alert(
                TITLE_HOP,
                "17 листопада діятимуть графіки обмеження потужності (ГОП).",
                "2026-11-16T22:31:00",
            )
        }

        result = await self.scrape(text, pages, evening)

        assert result.schedule is None
        assert result.notice is not None
        assert result.notice.kinds == [NoticeKind.SCHEDULED]
        assert result.notice.applies_on == date(2026, 11, 17)

    async def test_a_post_older_than_a_day_is_not_read(self) -> None:
        text = self.feed(TITLE_HAV, "2026-11-14T22:00:00")

        result = await self.scrape(text, {}, NOW)

        assert result.notice is None

    async def test_a_post_published_after_the_clock_is_not_read(self) -> None:
        text = self.feed(TITLE_HAV, "2026-11-16T22:00:00")

        result = await self.scrape(text, {}, NOW)

        assert result.notice is None

    async def test_a_cancelled_emergency_schedule_is_not_an_announcement(self) -> None:
        text = self.feed(TITLE_HAV, "2026-11-15T22:00:00")
        pages = {
            f"{API_URL}/alert?lang=uk": self.alert(
                TITLE_HAV,
                "ГАВ скасовано.",
                "2026-11-15T22:00:00",
            )
        }

        result = await self.scrape(text, pages, NOW)

        assert result.notice is None
