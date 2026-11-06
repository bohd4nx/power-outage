import pytest
from pydantic import Field, ValidationError

from app.core import QueryFilters


class Filters(QueryFilters):
    names: list[str] = Field(default_factory=list)
    numbers: list[int] = Field(default_factory=list)
    flag: bool | None = None


def test_a_repeated_value_counts_once_in_the_original_order() -> None:
    filters = Filters(names=["b", "a", "b", "a", "c"])

    assert filters.names == ["b", "a", "c"]


def test_every_list_field_is_deduplicated() -> None:
    filters = Filters(names=["a", "a"], numbers=[1, 1, 2])

    assert (filters.names, filters.numbers) == (["a"], [1, 2])


def test_scalar_values_are_left_alone() -> None:
    assert Filters(flag=True).flag is True


def test_an_unknown_parameter_is_rejected() -> None:
    with pytest.raises(ValidationError, match="extra_forbidden"):
        Filters.model_validate({"names": ["a"], "other": 1})
