from typing import cast

import pytest
from curl_cffi.requests import Response

from app.scrapers.client import looks_like_json
from app.scrapers.client.constants import BACKOFF_MAX
from app.scrapers.client.methods import backoff_delay, retry_after_seconds
from tests.unit.scrapers.client.fakes import FakeResponse


def response(retry_after: str | None) -> Response:
    return cast(Response, FakeResponse(retry_after=retry_after))


class TestLooksLikeJson:
    @pytest.mark.parametrize(
        "text",
        ['{"a": 1}', "[1, 2]", '  \n{"a": 1}'],
        ids=["object", "array", "leading whitespace"],
    )
    def test_accepts_a_document(self, text: str) -> None:
        assert looks_like_json(text)

    @pytest.mark.parametrize(
        "text",
        ["<html>challenge</html>", "", "   ", "ok"],
        ids=["html", "empty", "blank", "word"],
    )
    def test_rejects_anything_else(self, text: str) -> None:
        assert not looks_like_json(text)


class TestBackoffDelay:
    @pytest.mark.parametrize(
        ("attempt", "ceiling"),
        [(1, 1.0), (2, 2.0), (3, 4.0)],
        ids=["first", "second", "third"],
    )
    def test_doubles_with_jitter_between_half_and_full(
        self, attempt: int, ceiling: float
    ) -> None:
        delays = [backoff_delay(attempt) for _ in range(50)]

        assert all(ceiling / 2 <= delay <= ceiling for delay in delays)

    def test_is_capped_for_a_late_attempt(self) -> None:
        delays = [backoff_delay(20) for _ in range(50)]

        assert all(BACKOFF_MAX / 2 <= delay <= BACKOFF_MAX for delay in delays)


class TestRetryAfterSeconds:
    @pytest.mark.parametrize(
        ("header", "expected"),
        [("7", 7), ("0", 0), ("3600", BACKOFF_MAX)],
        ids=["seconds", "zero", "capped"],
    )
    def test_reads_whole_seconds(self, header: str, expected: float) -> None:
        assert retry_after_seconds(response(header)) == expected

    @pytest.mark.parametrize(
        "header",
        [None, "", "Wed, 21 Oct 2026 07:28:00 GMT", "1.5", "-3", "²"],
        ids=["missing", "empty", "http date", "fraction", "negative", "superscript"],
    )
    def test_ignores_what_is_not_whole_seconds(self, header: str | None) -> None:
        assert retry_after_seconds(response(header)) is None
