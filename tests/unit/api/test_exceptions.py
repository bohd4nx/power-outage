import pytest

from app.api.exceptions import (
    ApiError,
    InternalServerError,
    NotFoundError,
    ServiceUnavailableError,
)


class TestApiError:
    def test_it_is_a_bad_request_by_default(self) -> None:
        error = ApiError()

        assert (error.status_code, error.detail, error.headers) == (
            400,
            "Request is invalid",
            None,
        )

    def test_a_given_detail_replaces_the_default(self) -> None:
        error = NotFoundError("No schedule for region: x.")

        assert (error.detail, str(error)) == ("No schedule for region: x.",) * 2

    def test_an_empty_detail_falls_back_to_the_default(self) -> None:
        assert NotFoundError("").detail == "Requested resource was not found"

    def test_the_default_detail_of_the_class_is_not_overwritten(self) -> None:
        NotFoundError("custom")

        assert NotFoundError().detail == "Requested resource was not found"

    def test_headers_are_kept(self) -> None:
        assert ApiError(headers={"X-A": "1"}).headers == {"X-A": "1"}


@pytest.mark.parametrize(
    ("error", "status_code", "detail"),
    [
        pytest.param(
            NotFoundError(), 404, "Requested resource was not found", id="not-found"
        ),
        pytest.param(
            ServiceUnavailableError(),
            503,
            "Service temporarily unavailable",
            id="unavailable",
        ),
        pytest.param(
            InternalServerError(), 500, "Internal server error", id="internal"
        ),
    ],
)
def test_subclasses_carry_their_own_status_and_detail(
    error: ApiError, status_code: int, detail: str
) -> None:
    assert (error.status_code, error.detail) == (status_code, detail)


class TestServiceUnavailableError:
    def test_it_asks_the_client_to_retry_shortly(self) -> None:
        assert ServiceUnavailableError().headers == {"Retry-After": "5"}

    def test_the_retry_delay_can_be_given(self) -> None:
        error = ServiceUnavailableError("Database is down", retry_after=30)

        assert (error.detail, error.headers) == (
            "Database is down",
            {"Retry-After": "30"},
        )
