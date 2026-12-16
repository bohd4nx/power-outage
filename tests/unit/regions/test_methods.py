from datetime import timedelta

import pytest

from app.regions import (
    Freshness,
    Region,
    RegionFilters,
    RegionName,
    build_regions,
    freshness_of,
    is_stale,
)
from app.sources import SOURCE_PRIORITY
from tests.support.constants import NOW

STALE_AFTER = timedelta(minutes=45)


class TestIsStale:
    def test_a_region_never_checked_is_stale(self) -> None:
        assert is_stale(None, NOW, STALE_AFTER)

    def test_a_check_exactly_at_the_limit_is_still_fresh(self) -> None:
        assert not is_stale(NOW - STALE_AFTER, NOW, STALE_AFTER)

    def test_a_check_just_past_the_limit_is_stale(self) -> None:
        assert is_stale(NOW - STALE_AFTER - timedelta(seconds=1), NOW, STALE_AFTER)


class TestFreshnessOf:
    def test_no_schedule_means_no_data_even_when_checked(self) -> None:
        assert freshness_of(None, NOW, NOW, STALE_AFTER) is Freshness.NO_DATA

    def test_a_recent_check_is_fresh(self) -> None:
        assert freshness_of(NOW, NOW, NOW, STALE_AFTER) is Freshness.FRESH

    def test_an_old_check_is_stale(self) -> None:
        checked = NOW - timedelta(hours=2)

        assert freshness_of(NOW, checked, NOW, STALE_AFTER) is Freshness.STALE

    def test_a_schedule_that_was_never_checked_is_stale(self) -> None:
        assert freshness_of(NOW, None, NOW, STALE_AFTER) is Freshness.STALE


NAMES = {
    Region.CRIMEA: RegionName(
        "Автономна Республіка Крим", "Autonomous Republic of Crimea"
    ),
    Region.VINNYTSIA: RegionName("Вінницька область", "Vinnytsia Oblast"),
    Region.ZHYTOMYR: RegionName("Житомирська область", "Zhytomyr Oblast"),
    Region.IVANO_FRANKIVSK: RegionName(
        "Івано-Франківська область", "Ivano-Frankivsk Oblast"
    ),
    Region.LVIV: RegionName("Львівська область", "Lviv Oblast"),
    Region.ODESA: RegionName("Одеська область", "Odesa Oblast"),
    Region.KYIV: RegionName("Київ", "Kyiv"),
}
UPDATED = {Region.ODESA: NOW, Region.LVIV: NOW, Region.KYIV: NOW}
CHECKED = {
    Region.ODESA: NOW,
    Region.LVIV: NOW - timedelta(minutes=5),
    Region.KYIV: NOW - timedelta(hours=2),
}
WITHOUT_SCHEDULE = [
    Region.CRIMEA,
    Region.VINNYTSIA,
    Region.ZHYTOMYR,
    Region.IVANO_FRANKIVSK,
]


class TestBuildRegions:
    def test_the_keys_of_names_decide_which_regions_are_listed(self) -> None:
        listed = build_regions(NAMES, {}, {}, {}, NOW, STALE_AFTER)

        assert {info.region for info in listed} == set(NAMES) != set(Region)

    def test_no_names_give_no_regions(self) -> None:
        assert build_regions({}, UPDATED, CHECKED, {}, NOW, STALE_AFTER) == []

    def test_regions_without_data_have_no_schedule_and_no_data_status(self) -> None:
        listed = build_regions(NAMES, {}, {}, {}, NOW, STALE_AFTER)

        assert {info.status for info in listed} == {Freshness.NO_DATA}
        assert not any(info.has_schedule for info in listed)

    def test_regions_follow_the_ukrainian_alphabet(self) -> None:
        listed = build_regions(NAMES, {}, {}, {}, NOW, STALE_AFTER)

        assert [info.region for info in listed] == [
            Region.CRIMEA,
            Region.VINNYTSIA,
            Region.ZHYTOMYR,
            Region.IVANO_FRANKIVSK,
            Region.KYIV,
            Region.LVIV,
            Region.ODESA,
        ]

    def test_fresh_regions_go_before_stale_and_stale_before_without_data(self) -> None:
        listed = build_regions(NAMES, UPDATED, CHECKED, {}, NOW, STALE_AFTER)

        assert [info.region for info in listed] == [
            Region.LVIV,
            Region.ODESA,
            Region.KYIV,
            *WITHOUT_SCHEDULE,
        ]

    def test_a_region_has_a_schedule_when_it_has_an_update_time(self) -> None:
        listed = build_regions(NAMES, UPDATED, CHECKED, {}, NOW, STALE_AFTER)

        odesa = next(info for info in listed if info.region is Region.ODESA)

        assert (odesa.has_schedule, odesa.status, odesa.updated_at) == (
            True,
            Freshness.FRESH,
            NOW,
        )
        assert odesa.checked_at == NOW

    def test_a_stale_region_keeps_its_schedule_and_last_check(self) -> None:
        listed = build_regions(NAMES, UPDATED, CHECKED, {}, NOW, STALE_AFTER)

        kyiv = next(info for info in listed if info.region is Region.KYIV)

        assert (kyiv.has_schedule, kyiv.status, kyiv.checked_at) == (
            True,
            Freshness.STALE,
            CHECKED[Region.KYIV],
        )

    def test_names_come_from_the_given_directory(self) -> None:
        listed = build_regions(NAMES, {}, {}, {}, NOW, STALE_AFTER)

        odesa = next(info for info in listed if info.region is Region.ODESA)

        assert (odesa.name_ua, odesa.name_en) == tuple(NAMES[Region.ODESA])

    def test_sources_are_listed_per_region_and_default_to_empty(self) -> None:
        listed = build_regions(
            NAMES,
            UPDATED,
            CHECKED,
            {Region.ODESA: list(SOURCE_PRIORITY)},
            NOW,
            STALE_AFTER,
        )

        by_region = {info.region: info.sources for info in listed}

        assert (by_region[Region.ODESA], by_region[Region.LVIV]) == (
            list(SOURCE_PRIORITY),
            [],
        )

    def test_data_of_a_region_missing_from_names_is_ignored(self) -> None:
        names = {Region.ODESA: NAMES[Region.ODESA]}

        listed = build_regions(names, UPDATED, CHECKED, {}, NOW, STALE_AFTER)

        assert [info.region for info in listed] == [Region.ODESA]

    @pytest.mark.parametrize(
        ("filters", "expected"),
        [
            pytest.param(
                RegionFilters(has_schedule=True),
                {Region.LVIV, Region.ODESA, Region.KYIV},
                id="has-schedule",
            ),
            pytest.param(
                RegionFilters(status=Freshness.STALE), {Region.KYIV}, id="stale-only"
            ),
            pytest.param(
                RegionFilters(has_schedule=True, status=Freshness.FRESH),
                {Region.LVIV, Region.ODESA},
                id="both-filters",
            ),
            pytest.param(
                RegionFilters(has_schedule=False),
                set(WITHOUT_SCHEDULE),
                id="without-schedule",
            ),
            pytest.param(
                RegionFilters(has_schedule=True, status=Freshness.NO_DATA),
                set(),
                id="contradicting-filters",
            ),
        ],
    )
    def test_filters_narrow_the_list(
        self, filters: RegionFilters, expected: set[Region]
    ) -> None:
        listed = build_regions(NAMES, UPDATED, CHECKED, {}, NOW, STALE_AFTER, filters)

        assert {info.region for info in listed} == expected
