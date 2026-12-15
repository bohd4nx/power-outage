import pytest
from pydantic import ValidationError

from app.notices import MAX_TEXT_LENGTH, Notice, NoticeFilters, NoticeKind
from app.regions import Region
from tests.support.constants import TODAY


def notice(**changes: object) -> Notice:
    values: dict[str, object] = {
        "region": Region.KYIV,
        "kinds": [NoticeKind.SCHEDULED],
        "text": "Діють відключення",
    }
    return Notice.model_validate({**values, **changes})


class TestNoticeFingerprint:
    def test_it_is_stable(self) -> None:
        assert notice().fingerprint() == notice().fingerprint()

    def test_the_order_of_kinds_does_not_matter(self) -> None:
        first = notice(kinds=[NoticeKind.EMERGENCY, NoticeKind.SCHEDULED])
        second = notice(kinds=[NoticeKind.SCHEDULED, NoticeKind.EMERGENCY])

        assert first.fingerprint() == second.fingerprint()

    def test_another_text_is_another_notice(self) -> None:
        assert notice().fingerprint() != notice(text="Інший текст").fingerprint()

    def test_other_kinds_are_another_notice(self) -> None:
        assert notice().fingerprint() != notice(kinds=[NoticeKind.OTHER]).fingerprint()

    def test_the_day_does_not_make_it_another_notice(self) -> None:
        assert notice().fingerprint() == notice(applies_on=TODAY).fingerprint()


class TestNoticeValidation:
    def test_kinds_cannot_be_empty(self) -> None:
        with pytest.raises(ValidationError, match="kinds"):
            notice(kinds=[])

    def test_text_cannot_be_empty(self) -> None:
        with pytest.raises(ValidationError, match="text"):
            notice(text="")

    def test_text_cannot_exceed_the_limit(self) -> None:
        with pytest.raises(ValidationError, match="text"):
            notice(text="а" * (MAX_TEXT_LENGTH + 1))


class TestNoticeFilters:
    def test_repeated_values_are_counted_once(self) -> None:
        filters = NoticeFilters(
            region=[Region.KYIV, Region.KYIV], kind=[NoticeKind.OTHER, NoticeKind.OTHER]
        )

        assert (filters.region, filters.kind) == ([Region.KYIV], [NoticeKind.OTHER])

    def test_an_unknown_kind_is_rejected(self) -> None:
        with pytest.raises(ValidationError, match="kind"):
            NoticeFilters.model_validate({"kind": ["nonsense"]})

    def test_a_region_slug_is_read_as_the_region(self) -> None:
        filters = NoticeFilters.model_validate({"region": [Region.KYIV.value]})

        assert filters.region == [Region.KYIV]

    def test_an_unknown_region_is_rejected(self) -> None:
        with pytest.raises(ValidationError, match="region"):
            NoticeFilters.model_validate({"region": ["atlantis"]})
