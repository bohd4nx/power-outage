import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker


@pytest.fixture(autouse=True)
def sink_database(engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch) -> None:
    """`DatabaseSink` відкриває сесії з глобальної фабрики, яка дивиться на базу
    застосунку; тут вона має дивитися на тестову.
    """
    monkeypatch.setattr(
        "app.scrapers.runner.sink.session_factory",
        async_sessionmaker(engine, expire_on_commit=False),
    )
