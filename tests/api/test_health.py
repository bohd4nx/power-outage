from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.regions import Region
from app.sources import report_check, stale_after
from tests.support.constants import MOMENT


def test_health_reports_ok(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_health_answers_head_for_uptime_monitors(client: TestClient) -> None:
    response = client.head("/health")

    assert response.status_code == 200
    assert response.content == b""


def test_health_is_503_with_retry_after_when_database_is_down(
    client: TestClient, broken_database: None
) -> None:
    response = client.get("/health")

    assert response.status_code == 503
    assert response.json() == {"status": "down"}
    assert response.headers["Retry-After"] == "5"


def test_health_logs_the_unreachable_database(
    client: TestClient, broken_database: None, caplog: pytest.LogCaptureFixture
) -> None:
    client.get("/health")

    assert "database unreachable" in caplog.messages


def test_health_is_hidden_from_openapi(client: TestClient) -> None:
    assert "/health" not in client.get("/openapi.json").json()["paths"]


async def test_health_is_ok_while_the_worker_has_not_checked_anything_yet(
    client: TestClient,
) -> None:
    assert client.get("/health").status_code == 200


async def test_health_is_ok_while_a_source_was_checked_recently(
    client: TestClient, session: AsyncSession
) -> None:
    await report_check(session, "dtek", Region.KYIV, MOMENT - stale_after())
    await session.commit()

    assert client.get("/health").status_code == 200


async def test_health_is_503_when_no_source_was_checked_for_too_long(
    client: TestClient, session: AsyncSession
) -> None:
    await report_check(
        session, "dtek", Region.KYIV, MOMENT - stale_after() - timedelta(seconds=1)
    )
    await session.commit()

    response = client.get("/health")

    assert response.status_code == 503
    assert response.json() == {"status": "down", "worker": "stalled"}
    assert response.headers["Retry-After"] == "5"
