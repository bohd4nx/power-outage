from collections.abc import AsyncIterator, Iterator
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.database import get_session
from app.main import app
from app.sources import stale_after
from app.utils.dates import now
from tests.support.constants import MOMENT


@pytest.fixture
def client(engine: AsyncEngine) -> Iterator[TestClient]:
    """HTTP-клієнт до застосунку, що читає ту саму тестову базу, яку наповнює тест."""
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def test_session() -> AsyncIterator[AsyncSession]:
        async with factory() as db_session:
            yield db_session

    app.dependency_overrides[get_session] = test_session
    app.dependency_overrides[now] = lambda: MOMENT
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def lenient_client(client: TestClient) -> Iterator[TestClient]:
    """Клієнт, що віддає 500 як відповідь, а не піднімає виняток у тест."""
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture
def stale_check() -> datetime:
    """Остання успішна перевірка, давніша за `stale_after`."""
    return MOMENT - stale_after() - timedelta(minutes=1)


class BrokenSession:
    async def execute(self, *_: Any, **__: Any) -> None:
        raise OperationalError("SELECT secret_table", {}, Exception("password=hunter2"))

    scalars = execute


@pytest.fixture
def broken_database(client: TestClient) -> None:
    async def broken_session() -> AsyncIterator[BrokenSession]:
        yield BrokenSession()

    app.dependency_overrides[get_session] = broken_session
