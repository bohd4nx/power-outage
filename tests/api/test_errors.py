import logging

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.api.errors import register_exception_handlers
from app.api.exceptions import ApiError, NotFoundError, ServiceUnavailableError
from app.database import get_session
from app.main import app

ENDPOINTS = [
    "/v1/regions",
    "/v1/notices",
    "/v1/schedules",
    "/v1/queues?region=kyiv",
    "/v1/schedules/now?region=kyiv&queue=1.1",
]


class TestDatabaseDown:
    @pytest.mark.parametrize("path", ENDPOINTS)
    def test_it_is_a_503_with_retry_after(
        self, client: TestClient, broken_database: None, path: str
    ) -> None:
        response = client.get(path)

        assert response.status_code == 503
        assert response.headers["Retry-After"] == "5"
        assert response.json() == {"detail": "Service temporarily unavailable"}

    def test_the_body_never_leaks_internals(
        self, client: TestClient, broken_database: None
    ) -> None:
        response = client.get("/v1/regions")

        assert "hunter2" not in response.text
        assert "secret_table" not in response.text

    def test_a_failing_dependency_is_a_503_too(
        self, client: TestClient, caplog: pytest.LogCaptureFixture
    ) -> None:
        async def unreachable() -> None:
            raise OperationalError("SELECT 1", {}, ConnectionRefusedError("refused"))

        app.dependency_overrides[get_session] = unreachable

        with caplog.at_level(logging.ERROR):
            response = client.get("/v1/regions")

        assert response.status_code == 503
        assert "database failure on GET /v1/regions: OperationalError" in caplog.text

    def test_a_network_error_is_a_503(self, client: TestClient) -> None:
        async def unreachable() -> None:
            raise ConnectionRefusedError("db:5432 secret-host")

        app.dependency_overrides[get_session] = unreachable

        response = client.get("/v1/regions")

        assert response.status_code == 503
        assert "secret-host" not in response.text


class TestUnexpectedFailure:
    def test_it_is_a_500_that_never_leaks_internals(
        self, lenient_client: TestClient
    ) -> None:
        async def crash() -> None:
            raise RuntimeError("password=hunter2 in /srv/app/secret.py")

        app.dependency_overrides[get_session] = crash

        response = lenient_client.get("/v1/regions")

        assert response.status_code == 500
        assert response.json() == {"detail": "Internal server error"}
        assert "hunter2" not in response.text


class TestRouting:
    @pytest.mark.parametrize(
        ("method", "path"),
        [("get", "/nope"), ("get", "/v1"), ("get", "/v1/regions/")],
        ids=["unknown-route", "version-root", "trailing-slash"],
    )
    def test_unknown_paths_are_a_json_404(
        self, client: TestClient, method: str, path: str
    ) -> None:
        response = client.request(method, path, follow_redirects=False)

        assert response.status_code == 404
        assert response.json() == {"detail": "Not Found"}

    @pytest.mark.parametrize("method", ["post", "put", "delete", "patch"])
    def test_writing_is_not_allowed(self, client: TestClient, method: str) -> None:
        response = client.request(method, "/v1/regions")

        assert response.status_code == 405
        assert response.json() == {"detail": "Method Not Allowed"}

    def test_a_validation_error_keeps_the_fastapi_problem_list(
        self, client: TestClient
    ) -> None:
        detail = client.get("/v1/regions?status=old").json()["detail"]

        assert detail[0]["loc"] == ["query", "status"]

    def test_hostile_values_are_rejected_without_reaching_the_database(
        self, client: TestClient
    ) -> None:
        response = client.get("/v1/schedules", params={"region": "'; DROP TABLE x;--"})

        assert response.status_code == 422


class TestApiErrorHandler:
    @pytest.fixture
    def isolated(self) -> TestClient:
        isolated_app = FastAPI()
        register_exception_handlers(isolated_app)

        @isolated_app.get("/custom")
        async def custom() -> None:
            raise NotFoundError("Thing is gone")

        @isolated_app.get("/default")
        async def default() -> None:
            raise ApiError()

        @isolated_app.get("/busy")
        async def busy() -> None:
            raise ServiceUnavailableError(retry_after=9)

        return TestClient(isolated_app)

    def test_it_uses_the_status_and_detail_of_the_error(
        self, isolated: TestClient
    ) -> None:
        response = isolated.get("/custom")

        assert response.status_code == 404
        assert response.json() == {"detail": "Thing is gone"}

    def test_it_falls_back_to_the_default_detail(self, isolated: TestClient) -> None:
        response = isolated.get("/default")

        assert response.status_code == 400
        assert response.json() == {"detail": "Request is invalid"}

    def test_it_sends_the_headers_of_the_error(self, isolated: TestClient) -> None:
        response = isolated.get("/busy")

        assert response.status_code == 503
        assert response.headers["Retry-After"] == "9"
