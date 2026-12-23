import pytest
from pydantic import TypeAdapter, ValidationError

from app.regions import Freshness, FreshnessStatus, Region, RegionList, RegionSlug


class TestRegionSlug:
    def test_a_known_slug_becomes_the_region(self) -> None:
        assert TypeAdapter(RegionSlug).validate_python(Region.KYIV.value) is Region.KYIV

    def test_an_unknown_slug_is_rejected(self) -> None:
        with pytest.raises(ValidationError):
            TypeAdapter(RegionSlug).validate_python("atlantis")


class TestRegionList:
    def test_slugs_become_regions(self) -> None:
        found = TypeAdapter(RegionList).validate_python(
            [Region.KYIV, Region.LVIV.value]
        )

        assert found == [Region.KYIV, Region.LVIV]

    def test_a_list_longer_than_all_regions_is_rejected(self) -> None:
        with pytest.raises(ValidationError, match="at most"):
            TypeAdapter(RegionList).validate_python([Region.KYIV] * (len(Region) + 1))

    def test_a_list_with_an_unknown_slug_is_rejected(self) -> None:
        with pytest.raises(ValidationError):
            TypeAdapter(RegionList).validate_python([Region.KYIV, "atlantis"])


class TestFreshnessStatus:
    @pytest.mark.parametrize("status", list(Freshness), ids=lambda s: s.name)
    def test_every_freshness_is_accepted(self, status: Freshness) -> None:
        assert TypeAdapter(FreshnessStatus).validate_python(status.value) is status

    def test_an_unknown_status_is_rejected(self) -> None:
        with pytest.raises(ValidationError):
            TypeAdapter(FreshnessStatus).validate_python("expired")
