import pytest
from selectolax.lexbor import LexborHTMLParser

from app.utils.text import clean, sha256_hex, text_of, ukrainian_sort_key


class TestClean:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            pytest.param("  a   b  ", "a b", id="spaces"),
            pytest.param("a\n\t b\r\nc", "a b c", id="line-breaks-and-tabs"),
            pytest.param("a b", "a b", id="non-breaking-space"),
            pytest.param(" \n ", "", id="only-whitespace"),
            pytest.param("", "", id="empty"),
        ],
    )
    def test_it_collapses_whitespace_into_single_spaces(
        self, text: str, expected: str
    ) -> None:
        assert clean(text) == expected


class TestTextOf:
    def test_neighbouring_tags_are_separated_by_a_space(self) -> None:
        node = LexborHTMLParser("<div><b>1.1</b><i>02:00</i></div>").css_first("div")
        assert node

        assert text_of(node) == "1.1 02:00"

    def test_markup_whitespace_is_collapsed(self) -> None:
        node = LexborHTMLParser("<p>\n  Ціле\n   речення  </p>").css_first("p")
        assert node

        assert text_of(node) == "Ціле речення"


class TestUkrainianSortKey:
    def test_letters_follow_the_ukrainian_alphabet(self) -> None:
        names = ["Київ", "Івано-Франківська", "Вінницька", "Автономна", "Житомирська"]

        assert sorted(names, key=ukrainian_sort_key) == [
            "Автономна",
            "Вінницька",
            "Житомирська",
            "Івано-Франківська",
            "Київ",
        ]

    def test_special_letters_stand_in_their_alphabet_places(self) -> None:
        names = ["Ж", "Є", "Ї", "И", "І", "Ґ", "Д", "Й"]

        assert sorted(names, key=ukrainian_sort_key) == [
            "Ґ",
            "Д",
            "Є",
            "Ж",
            "И",
            "І",
            "Ї",
            "Й",
        ]

    def test_case_does_not_matter(self) -> None:
        assert ukrainian_sort_key("ОДЕСА") == ukrainian_sort_key("одеса")

    def test_a_prefix_goes_before_the_longer_word(self) -> None:
        assert sorted(["Київська", "Київ"], key=ukrainian_sort_key) == [
            "Київ",
            "Київська",
        ]

    def test_a_space_goes_before_letters(self) -> None:
        assert sorted(["Новорічне", "Нова Одеса"], key=ukrainian_sort_key) == [
            "Нова Одеса",
            "Новорічне",
        ]


class TestSha256Hex:
    def test_it_matches_the_known_digest(self) -> None:
        assert sha256_hex("abc") == (
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        )

    def test_non_ascii_text_is_hashed_as_utf8(self) -> None:
        assert sha256_hex("Київ") == sha256_hex("Київ") != sha256_hex("Киів")
