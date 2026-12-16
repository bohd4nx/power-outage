import logging
import socket

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.api.errors import register_exception_handlers
from app.api.exceptions import ApiError, NotFoundError, ServiceUnavailableError
from app.regions import Region
from app.schedules import (
    NoSchedulesYetError,
    QueueNotFoundError,
    RegionNotFoundError,
    ScheduleNotFoundError,
)


def raising(error: Exception) -> TestClient:
    app = FastAPI()
    register_exception_handlers(app)

    @app.get("/boom")
    def boom() -> None:
        raise error

    return TestClient(app, raise_server_exceptions=False)


class TestApiErrors:
    def test_an_api_error_becomes_its_status_and_detail(self) -> None:
        response = raising(NotFoundError("Nothing here.")).get("/boom")

        assert (response.status_code, response.json()) == (
            404,
            {"detail": "Nothing here."},
        )

    def test_headers_of_the_error_reach_the_response(self) -> None:
        response = raising(ServiceUnavailableError(retry_after=9)).get("/boom")

        assert (response.status_code, response.headers["Retry-After"]) == (503, "9")

    def test_a_plain_api_error_is_a_bad_request(self) -> None:
        response = raising(ApiError("Bad filter.", {"X-Reason": "filter"})).get("/boom")

        assert (response.status_code, response.headers["X-Reason"]) == (400, "filter")


class TestScheduleNotFound:
    @pytest.mark.parametrize(
        "error",
        [
            pytest.param(RegionNotFoundError([Region.LVIV]), id="region"),
            pytest.param(NoSchedulesYetError(), id="no-schedules"),
            pytest.param(QueueNotFoundError(["9.9"]), id="queue"),
            pytest.param(ScheduleNotFoundError("Custom."), id="base"),
        ],
    )
    def test_the_domain_error_is_a_404_with_its_message(
        self, error: ScheduleNotFoundError
    ) -> None:
        response = raising(error).get("/boom")

        assert (response.status_code, response.json()) == (404, {"detail": str(error)})


class TestDatabaseFailures:
    @pytest.mark.parametrize(
        "error",
        [
            pytest.param(
                OperationalError("SELECT secret", {}, Exception("password=hunter2")),
                id="sqlalchemy",
            ),
            pytest.param(ConnectionRefusedError("db:5432"), id="refused"),
            pytest.param(TimeoutError("timed out"), id="timeout"),
            pytest.param(socket.gaierror("no such host"), id="dns"),
        ],
    )
    def test_they_are_503_with_retry_after_and_no_internals(
        self, error: Exception
    ) -> None:
        response = raising(error).get("/boom")

        assert (response.status_code, response.headers["Retry-After"]) == (503, "5")
        assert response.json() == {"detail": "Service temporarily unavailable"}

    def test_the_failure_is_logged_with_the_request(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.ERROR):
            raising(ConnectionRefusedError("db")).get("/boom")

        assert "database failure on GET /boom: ConnectionRefusedError" in caplog.text


class TestUnexpectedErrors:
    def test_they_are_500_without_leaking_the_message(self) -> None:
        response = raising(ValueError("secret detail")).get("/boom")

        assert (response.status_code, response.json()) == (
            500,
            {"detail": "Internal server error"},
        )

    def test_a_file_error_of_the_code_is_not_a_database_failure(self) -> None:
        response = raising(FileNotFoundError("logging.json")).get("/boom")

        assert response.status_code == 500
        assert "Retry-After" not in response.headers
