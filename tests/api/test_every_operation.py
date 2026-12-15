from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.main import app
from app.regions import Region
from tests.support.database import add_notice, add_schedule
from tests.support.factories import make_schedule

CACHE_CONTROL = "public, max-age=30"
QUERY_VALUES = {"region": Region.KYIV.value, "queue": "1.1"}


def get_operations() -> list[tuple[str, dict[str, Any]]]:
    paths: dict[str, dict[str, Any]] = app.openapi()["paths"]
    return [(path, item["get"]) for path, item in paths.items() if "get" in item]


def url_of(path: str, operation: dict[str, Any]) -> str:
    """Адреса з валідними параметрами; невідомий обов'язковий параметр — помилка
    тесту, тож нову операцію доведеться описати тут свідомо.
    """
    parameters = operation.get("parameters", [])
    query = "&".join(
        f"{p['name']}={QUERY_VALUES[p['name']]}"
        for p in parameters
        if p["in"] == "query" and p.get("required")
    )
    return f"{path}?{query}" if query else path


OPERATIONS = [
    pytest.param(path, operation, id=path) for path, operation in get_operations()
]


@pytest.fixture(autouse=True)
async def seeded(session: AsyncSession) -> None:
    await add_schedule(session, make_schedule(Region.KYIV))
    await add_notice(session, Region.KYIV)


def test_the_openapi_lists_operations_to_check() -> None:
    assert len(OPERATIONS) >= 4


@pytest.mark.parametrize(("path", "operation"), OPERATIONS)
class TestEveryGetOperation:
    def test_is_versioned(self, path: str, operation: dict[str, Any]) -> None:
        assert path.startswith("/v1/")

    def test_a_success_carries_etag_and_cache_control(
        self, client: TestClient, path: str, operation: dict[str, Any]
    ) -> None:
        response = client.get(url_of(path, operation))

        assert response.status_code == 200
        assert response.headers["ETag"]
        assert response.headers["Cache-Control"] == CACHE_CONTROL

    def test_a_matching_etag_gives_an_empty_304_with_the_same_headers(
        self, client: TestClient, path: str, operation: dict[str, Any]
    ) -> None:
        url = url_of(path, operation)
        first = client.get(url)

        again = client.get(url, headers={"If-None-Match": first.headers["ETag"]})

        assert again.status_code == 304
        assert again.content == b""
        assert again.headers["ETag"] == first.headers["ETag"]
        assert again.headers["Cache-Control"] == CACHE_CONTROL


def test_health_is_deliberately_not_cacheable(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert "ETag" not in response.headers
