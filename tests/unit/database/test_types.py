import pytest
from sqlalchemy.dialects import postgresql

from app.database.types import RegionType
from app.regions import Region

DIALECT = postgresql.dialect()  # type: ignore[no-untyped-call]


def column() -> RegionType:
    return RegionType()


class TestRegionType:
    def test_a_region_is_stored_as_its_slug(self) -> None:
        assert column().process_bind_param(Region.KYIV, DIALECT) == Region.KYIV.value

    def test_a_stored_slug_is_read_as_the_region(self) -> None:
        assert column().process_result_value(Region.LVIV.value, DIALECT) is Region.LVIV

    def test_null_stays_null_both_ways(self) -> None:
        column_ = column()

        assert (
            column_.process_bind_param(None, DIALECT),
            column_.process_result_value(None, DIALECT),
        ) == (None, None)

    def test_an_unknown_stored_slug_is_an_error(self) -> None:
        with pytest.raises(ValueError, match="atlantis"):
            column().process_result_value("atlantis", DIALECT)
