import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.database import get_session
from app.database.sources import SourceRegion
from app.regions import Region
from tests.support.constants import MOMENT


@pytest.fixture(autouse=True)
def test_factory(engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.database.session.session_factory",
        async_sessionmaker(engine, expire_on_commit=False),
    )


async def test_the_session_is_usable_inside_the_generator() -> None:
    async for session in get_session():
        found = await session.scalar(text("SELECT 1"))

    assert isinstance(session, AsyncSession)
    assert found == 1


async def test_the_session_is_released_after_the_generator_ends() -> None:
    async for session in get_session():
        await session.scalar(text("SELECT 1"))
        assert session.in_transaction()

    assert not session.in_transaction()


async def test_nothing_is_committed_by_itself(session: AsyncSession) -> None:
    async for request_session in get_session():
        request_session.add(
            SourceRegion(
                source="dtek",
                region=Region.KYIV,
                last_checked_at=MOMENT,
                consecutive_failures=0,
            )
        )
        await request_session.flush()

    assert await session.scalar(select(func.count()).select_from(SourceRegion)) == 0
