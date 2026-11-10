import pytest

from app.utils.caching import (
    CACHE_CONTROL,
    etag_matches,
    etag_response,
    make_etag,
)

BODY = b'{"regions": []}'


class TestMakeEtag:
    def test_it_is_a_quoted_strong_validator(self) -> None:
        etag = make_etag("a")

        assert (etag[0], etag[-1], len(etag)) == ('"', '"', 34)

    def test_the_same_parts_give_the_same_etag(self) -> None:
        assert make_etag("a", "b") == make_etag("a", "b")

    def test_different_parts_give_different_etags(self) -> None:
        assert make_etag("a", "b") != make_etag("a", "c")

    def test_the_order_of_parts_matters(self) -> None:
        assert make_etag("a", "b") != make_etag("b", "a")


class TestEtagMatches:
    ETAG = '"abc"'

    @pytest.mark.parametrize(
        "header",
        [
            pytest.param('"abc"', id="exact"),
            pytest.param('W/"abc"', id="weak"),
            pytest.param('"x", "abc"', id="in-a-list"),
            pytest.param('"x","abc" , "y"', id="list-without-spaces"),
            pytest.param('"x", W/"abc"', id="weak-in-a-list"),
            pytest.param("*", id="wildcard"),
            pytest.param("  *  ", id="padded-wildcard"),
        ],
    )
    def test_the_header_names_this_etag(self, header: str) -> None:
        assert etag_matches(header, self.ETAG)

    @pytest.mark.parametrize(
        "header",
        [
            pytest.param(None, id="absent"),
            pytest.param("", id="empty"),
            pytest.param('"other"', id="other-etag"),
            pytest.param('"x", "y"', id="list-without-it"),
            pytest.param("abc", id="unquoted"),
            pytest.param('"abc', id="broken-quote"),
        ],
    )
    def test_the_header_does_not_name_this_etag(self, header: str | None) -> None:
        assert not etag_matches(header, self.ETAG)


class TestEtagResponse:
    def test_a_new_client_gets_the_body_with_cache_headers(self) -> None:
        response = etag_response(BODY, None)

        assert (
            response.status_code,
            response.body,
            response.media_type,
            response.headers["ETag"],
            response.headers["Cache-Control"],
        ) == (
            200,
            BODY,
            "application/json",
            make_etag(BODY.decode()),
            CACHE_CONTROL,
        )

    def test_a_client_that_has_the_body_gets_an_empty_304(self) -> None:
        etag = make_etag(BODY.decode())

        response = etag_response(BODY, etag)

        assert (
            response.status_code,
            response.body,
            response.headers["ETag"],
            response.headers["Cache-Control"],
        ) == (304, b"", etag, CACHE_CONTROL)

    def test_a_weak_validator_also_gets_304(self) -> None:
        response = etag_response(BODY, f"W/{make_etag(BODY.decode())}")

        assert response.status_code == 304

    def test_a_stale_validator_gets_the_new_body(self) -> None:
        response = etag_response(BODY, make_etag("old"))

        assert (response.status_code, response.body) == (200, BODY)

    def test_the_etag_changes_with_the_body(self) -> None:
        assert (
            etag_response(b"[1]", None).headers["ETag"]
            != etag_response(b"[2]", None).headers["ETag"]
        )


class TestEtagResponseWithState:
    STATE = b'{"power": "on"}'

    def body(self, at: str) -> bytes:
        return b'{"at": "%s", "power": "on"}' % at.encode()

    def test_the_etag_is_taken_from_the_state_not_from_the_body(self) -> None:
        response = etag_response(self.body("03:00"), None, self.STATE)

        assert response.headers["ETag"] == make_etag(self.STATE.decode())

    def test_a_changed_field_outside_the_state_keeps_the_etag(self) -> None:
        first = etag_response(self.body("03:00"), None, self.STATE)
        second = etag_response(self.body("03:15"), None, self.STATE)

        assert first.headers["ETag"] == second.headers["ETag"]
        assert first.body != second.body

    def test_a_changed_state_changes_the_etag(self) -> None:
        first = etag_response(self.body("03:00"), None, self.STATE)
        second = etag_response(self.body("03:00"), None, b'{"power": "off"}')

        assert first.headers["ETag"] != second.headers["ETag"]

    def test_a_client_that_has_the_state_gets_304_though_the_body_changed(self) -> None:
        etag = make_etag(self.STATE.decode())

        response = etag_response(self.body("03:15"), etag, self.STATE)

        assert (response.status_code, response.body) == (304, b"")

    def test_the_body_etag_is_not_a_match_when_a_state_is_given(self) -> None:
        body = self.body("03:00")

        response = etag_response(body, make_etag(body.decode()), self.STATE)

        assert (response.status_code, response.body) == (200, body)

    def test_without_a_state_the_etag_follows_the_body_as_before(self) -> None:
        body = self.body("03:00")

        assert etag_response(body, None).headers["ETag"] == make_etag(body.decode())
