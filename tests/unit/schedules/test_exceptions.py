from app.regions import Region
from app.schedules import NoDaysError, RegionDaysNotFoundError


def test_missing_days_name_the_regions_that_lack_them() -> None:
    error = RegionDaysNotFoundError([Region.KYIV, Region.LVIV])

    assert (
        str(error)
        == f"No schedule for today or tomorrow in: {Region.KYIV}, {Region.LVIV}."
    )


def test_no_days_at_all_has_its_own_message() -> None:
    assert str(NoDaysError()) == "No schedule for today or tomorrow."
