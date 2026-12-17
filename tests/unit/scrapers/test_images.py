from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from app.scrapers import (
    ParseError,
    digit_sheet,
    ink_mask,
    inked_spans,
    open_image,
    pick_digit,
    rgb_at,
)

pytestmark = pytest.mark.unit


def png(size: tuple[int, int] = (4, 3), colour: str = "red") -> bytes:
    out = BytesIO()
    Image.new("RGB", size, colour).save(out, format="PNG")
    return out.getvalue()


class TestOpenImage:
    def test_opens_any_picture_as_rgb(self) -> None:
        image = open_image(png())

        assert image.mode == "RGB"
        assert rgb_at(image, 1, 1) == (255, 0, 0)

    def test_not_a_picture_is_a_parse_error(self) -> None:
        with pytest.raises(ParseError, match="unreadable"):
            open_image(b"not a picture")

    def test_a_picture_over_the_pixel_limit_is_a_parse_error(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 1)

        with pytest.raises(ParseError, match="unreadable"):
            open_image(png())

    def test_another_size_than_expected_is_a_parse_error(self) -> None:
        with pytest.raises(ParseError, match=r"expected \(5, 5\)"):
            open_image(png(), (5, 5))

    def test_the_expected_size_passes(self) -> None:
        assert open_image(png(), (4, 3)).size == (4, 3)


class TestInkedSpans:
    def image(self) -> Image.Image:
        image = Image.new("L", (10, 6), 255)
        image.paste(0, (1, 1, 3, 3))
        image.paste(0, (6, 4, 9, 6))
        return image

    def test_columns_with_ink(self) -> None:
        assert inked_spans(ink_mask(self.image(), 128), 0) == [(1, 3), (6, 9)]

    def test_rows_with_ink(self) -> None:
        assert inked_spans(ink_mask(self.image(), 128), 1) == [(1, 3), (4, 6)]

    def test_no_ink_no_spans(self) -> None:
        assert inked_spans(ink_mask(Image.new("L", (5, 5), 255), 128), 0) == []


class TestPickDigit:
    def test_takes_the_closest_one(self) -> None:
        assert pick_digit([(9.0, "1"), (3.0, "7"), (20.0, "2")], 10, 5) == "7"

    def test_one_too_far_from_every_template_is_a_parse_error(self) -> None:
        with pytest.raises(ParseError, match="unrecognised"):
            pick_digit([(30.0, "1"), (50.0, "2")], 10, 5)

    def test_one_too_close_to_the_runner_up_is_a_parse_error(self) -> None:
        with pytest.raises(ParseError, match="unrecognised"):
            pick_digit([(3.0, "6"), (5.0, "8")], 10, 5)


class TestDigitSheet:
    def test_cuts_the_sheet_into_digits_and_variants(self, tmp_path: Path) -> None:
        sheet = Image.new("L", (40, 8), 255)
        path = tmp_path / "digits.png"
        sheet.save(path)

        found = digit_sheet(path, (4, 4))

        assert len(found) == 10
        assert {len(variants) for variants in found} == {2}
        assert found[0][0].size == (4, 4)
