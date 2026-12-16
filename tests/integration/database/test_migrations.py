import os
import subprocess
import sys
from collections.abc import Iterator

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.constants import ROOT
from app.regions import Region


def alembic(database_url: str, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(ROOT / "alembic.ini"), *arguments],
        env={**os.environ, "DATABASE_URL": database_url},
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )


@pytest.fixture
def at_head(migrated_url: str) -> Iterator[str]:
    """Тест, що відкочує схему, не залишає її не на `head` для наступних."""
    yield migrated_url
    alembic(migrated_url, "upgrade", "head")


async def test_regions_table_matches_the_enum(engine: AsyncEngine) -> None:
    async with engine.connect() as connection:
        rows = await connection.execute(
            text("SELECT slug, name_ua, name_en FROM regions")
        )

        found = [tuple(row) for row in rows]

    assert {slug for slug, _, _ in found} == {region.value for region in Region}
    assert all(name_ua and name_en for _, name_ua, name_en in found)


@pytest.mark.parametrize(
    "insert",
    [
        pytest.param(
            "INSERT INTO schedule_snapshots (source, region, content_hash, data, "
            "source_updated_at, last_day) "
            "VALUES ('dtek', 'atlantis', 'h', '{}', now(), current_date)",
            id="snapshots",
        ),
        pytest.param(
            "INSERT INTO source_regions (source, region, last_checked_at, "
            "consecutive_failures) VALUES ('dtek', 'atlantis', now(), 0)",
            id="source_regions",
        ),
    ],
)
async def test_an_unknown_region_cannot_be_stored(
    engine: AsyncEngine, insert: str
) -> None:
    with pytest.raises(IntegrityError, match="fk_"):
        async with engine.begin() as connection:
            await connection.execute(text(insert))


async def test_a_region_in_use_cannot_be_deleted(engine: AsyncEngine) -> None:
    async with engine.begin() as connection:
        await connection.execute(
            text(
                "INSERT INTO source_regions (source, region, last_checked_at, "
                "consecutive_failures) VALUES ('dtek', 'kyiv', now(), 0)"
            )
        )

    with pytest.raises(IntegrityError, match="fk_"):
        async with engine.begin() as connection:
            await connection.execute(text("DELETE FROM regions WHERE slug = 'kyiv'"))


def test_models_and_migrations_agree(migrated_url: str) -> None:
    result = alembic(migrated_url, "check")

    assert "No new upgrade operations detected" in result.stdout


async def test_the_schema_can_be_downgraded_to_base_and_rebuilt(
    engine: AsyncEngine, at_head: str
) -> None:
    alembic(at_head, "downgrade", "base")
    async with engine.connect() as connection:
        left = await connection.execute(
            text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'public' AND table_name <> 'alembic_version'"
            )
        )
        after_downgrade = [row[0] for row in left]

    alembic(at_head, "upgrade", "head")
    async with engine.connect() as connection:
        slugs = await connection.execute(text("SELECT count(*) FROM regions"))
        rebuilt = slugs.scalar_one()

    assert after_downgrade == []
    assert rebuilt == len(Region)
