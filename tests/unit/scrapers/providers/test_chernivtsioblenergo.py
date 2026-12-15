import pytest

from app.regions import Region
from app.schedules import SLOTS_PER_DAY
from app.scrapers import ParseError
from app.scrapers.chernivtsioblenergo import ChernivtsiService
from app.scrapers.chernivtsioblenergo.constants import NEXT_URL, URL
from app.scrapers.chernivtsioblenergo.methods import build_schedule, row_slots
from tests.support.constants import NOW, TODAY, TOMORROW
from tests.support.factories import UNKNOWN
from tests.support.fixtures import load_fixture
from tests.support.http import FakeHttp

MARK_TAGS = {"з": "<u>з</u>", "в": "<o>в</o>", "м": "<s>мз</s>"}


def cells(marks: str) -> str:
    return "".join(MARK_TAGS.get(mark, f"<u>{mark}</u>") for mark in marks)


@pytest.fixture
def page() -> str:
    return load_fixture("chernivtsi_page.html")


@pytest.fixture
def next_page(page: str) -> str:
    return page.replace("<p>16.11.2026 </p>", "<p>17.11.2026 </p>", 1)


class TestBuildSchedule:
    def test_the_real_page_has_twelve_groups_named_as_the_operator_names_them(
        self, page: str
    ) -> None:
        schedule = build_schedule(page, Region.CHERNIVTSI)

        assert schedule.region is Region.CHERNIVTSI
        assert list(schedule.days) == [TODAY]
        assert list(schedule.days[TODAY]) == [str(group) for group in range(1, 13)]

    def test_group_one_shows_possible_power_as_unknown(self, page: str) -> None:
        # 12:00-14:00 і 15:30-17:30 вимкнено, після кожного проміжку клітинка
        # «можливо заживлені».
        slots = build_schedule(page, Region.CHERNIVTSI).days[TODAY]["1"]

        assert slots == (
            "1" * 24 + "2222" + "0" + "1" * 7 + "2222" + "0" + "1" * 3 + "2222"
        )

    def test_the_update_time_is_the_stated_time_on_the_grids_date(
        self, page: str
    ) -> None:
        schedule = build_schedule(page, Region.CHERNIVTSI)

        assert schedule.updated_at.isoformat() == "2026-11-16T03:30:00+02:00"

    def test_the_next_page_adds_tomorrow_stamped_with_the_todays_update_time(
        self, page: str, next_page: str
    ) -> None:
        schedule = build_schedule(page, Region.CHERNIVTSI, next_page)

        assert list(schedule.days) == [TODAY, TOMORROW]
        assert schedule.days[TOMORROW] == schedule.days[TODAY]
        assert schedule.updated_at.isoformat() == "2026-11-16T03:30:00+02:00"

    def test_a_next_page_without_outages_is_not_published_yet(
        self, page: str, next_page: str
    ) -> None:
        unpublished = next_page.replace("<o>в</o>", "<u>з</u>")

        schedule = build_schedule(page, Region.CHERNIVTSI, unpublished)

        assert list(schedule.days) == [TODAY]

    def test_a_next_page_on_the_same_date_does_not_replace_today(
        self, page: str
    ) -> None:
        schedule = build_schedule(page, Region.CHERNIVTSI, page)

        assert list(schedule.days) == [TODAY]

    @pytest.mark.parametrize(
        ("old", "new", "message"),
        [
            ('<div id="gsv"', '<div id="other"', "grid not found"),
            ("<p>16.11.2026 </p>", "<p>yesterday</p>", "unreadable date"),
            ("<ul><p>16.11.2026 </p>", "<ul>", "unreadable date"),
            ("<b>3:30</b>", "<b>soon</b>", "unreadable update time"),
            ("<b>3:30</b>", "", "update time not found"),
        ],
        ids=[
            "no-grid",
            "bad-date",
            "no-date",
            "bad-update-time",
            "no-update-time",
        ],
    )
    def test_a_changed_layout_is_a_parse_error(
        self, page: str, old: str, new: str, message: str
    ) -> None:
        with pytest.raises(ParseError, match=message):
            build_schedule(page.replace(old, new, 1), Region.CHERNIVTSI)

    def test_a_grid_without_a_date_element_is_a_parse_error(self) -> None:
        html = '<div id="gsv_a"><b>3:30</b></div><div id="gsv"></div>'

        with pytest.raises(ParseError, match="grid date not found"):
            build_schedule(html, Region.CHERNIVTSI)

    def test_a_grid_without_group_rows_is_a_parse_error(self) -> None:
        html = (
            '<div id="gsv_a"><b>3:30</b></div>'
            '<div id="gsv"><ul><p>16.11.2026</p></ul></div>'
        )

        with pytest.raises(ParseError, match="no group rows"):
            build_schedule(html, Region.CHERNIVTSI)

    def test_a_row_with_a_foreign_id_is_not_a_group(self) -> None:
        html = (
            '<div id="gsv_a"><b>3:30</b></div>'
            '<div id="gsv"><ul><p>16.11.2026</p></ul>'
            f'<div id="info">{cells("з" * SLOTS_PER_DAY)}</div></div>'
        )

        with pytest.raises(ParseError, match="no group rows"):
            build_schedule(html, Region.CHERNIVTSI)


class TestRowSlots:
    def test_a_row_is_one_cell_per_slot_of_three_marks(self) -> None:
        assert (
            row_slots(f"<div>{cells('з' * (SLOTS_PER_DAY - 1) + 'в')}</div>")
            == "1" * (SLOTS_PER_DAY - 1) + "2"
        )
        assert (
            row_slots(f"<div>{cells('м' * SLOTS_PER_DAY)}</div>")
            == UNKNOWN * SLOTS_PER_DAY
        )

    @pytest.mark.parametrize(
        "marks",
        ["з" * (SLOTS_PER_DAY - 1), "з" * (SLOTS_PER_DAY + 1), ""],
        ids=["short", "long", "empty"],
    )
    def test_a_row_of_the_wrong_length_is_a_parse_error(self, marks: str) -> None:
        with pytest.raises(ParseError, match="cells"):
            row_slots(f"<div>{cells(marks)}</div>")

    def test_an_unknown_mark_is_a_parse_error_not_a_guess(self) -> None:
        with pytest.raises(ParseError, match="unknown slot mark"):
            row_slots(f"<div>{cells('з' * (SLOTS_PER_DAY - 1))}<u>х</u></div>")


class TestService:
    async def test_the_service_fetches_the_page_and_builds_the_schedule(
        self, page: str
    ) -> None:
        http = FakeHttp({URL: page, NEXT_URL: page.replace("16.11.2026", "17.11.2026")})

        result = await ChernivtsiService(http, lambda: NOW).scrape(Region.CHERNIVTSI)

        assert sorted(http.urls) == sorted([URL, NEXT_URL])
        assert result.schedule is not None
        assert result.schedule.days[TODAY]["1"][24:28] == "2222"
        assert TOMORROW in result.schedule.days
        assert result.notice is None

    async def test_a_layout_change_fails_the_scrape(self, page: str) -> None:
        http = FakeHttp(page.replace("<b>3:30</b>", "", 1))

        with pytest.raises(ParseError):
            await ChernivtsiService(http, lambda: NOW).scrape(Region.CHERNIVTSI)
