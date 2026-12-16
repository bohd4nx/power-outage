import asyncio
import os
import subprocess
import sys
from collections.abc import AsyncIterator, Iterable
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from app.core.constants import ROOT

TESTS = Path(__file__).resolve().parent


def pytest_collection_modifyitems(items: Iterable[pytest.Item]) -> None:
    """Маркери задає розташування: `unit/` — без I/O, решта працює з базою."""
    for item in items:
        layer = Path(item.path).relative_to(TESTS).parts[0]
        item.add_marker(pytest.mark.unit if layer == "unit" else pytest.mark.db)


@pytest.fixture(scope="session")
def database_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL")
    if url is None:
        pytest.skip("TEST_DATABASE_URL is not set")
    return url


@pytest.fixture(scope="session")
def migrated_url(database_url: str) -> str:
    """Порожня база, піднята справжніми міграціями."""

    async def wipe() -> None:
        # NullPool: кожен asyncio.run() — це окремий цикл; з'єднання з пулу не можуть
        # переходити між циклами.
        engine = create_async_engine(database_url, poolclass=NullPool)
        async with engine.begin() as connection:
            await connection.execute(text("DROP SCHEMA public CASCADE"))
            await connection.execute(text("CREATE SCHEMA public"))
        await engine.dispose()

    asyncio.run(wipe())
    subprocess.run(
        [
            sys.executable,
            "-m",
            "alembic",
            "-c",
            str(ROOT / "alembic.ini"),
            "upgrade",
            "head",
        ],
        env={**os.environ, "DATABASE_URL": database_url},
        cwd=ROOT,
        check=True,
    )
    return database_url


@pytest.fixture
async def engine(migrated_url: str) -> AsyncIterator[AsyncEngine]:
    """Мігрована база з порожніми таблицями даних (початкові `regions` лишаються)."""
    test_engine = create_async_engine(migrated_url, poolclass=NullPool)
    async with test_engine.begin() as connection:
        await connection.execute(
            text("TRUNCATE schedule_snapshots, source_regions RESTART IDENTITY")
        )
    yield test_engine
    await test_engine.dispose()


@pytest.fixture
async def session(engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    async with async_sessionmaker(engine, expire_on_commit=False)() as test_session:
        yield test_session
