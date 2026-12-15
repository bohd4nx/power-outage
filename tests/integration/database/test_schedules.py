import asyncio
from datetime import timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.database.schedules import (
    CurrentSnapshot,
    ScheduleSnapshot,
    delete_old_snapshots,
    get_latest_content_hash,
    list_current_snapshots,
    list_snapshots_by_ids,
    lock_source_region,
)
from app.database.sources import record_failure, record_success
from app.regions import Region
from app.schedules import ingest
from tests.support.constants import DAY, MOMENT
from tests.support.database import add_history, add_schedule
from tests.support.factories import day_slots, make_schedule


class TestGetLatestContentHash:
    async def test_returns_none_for_a_pair_never_stored(
        self, session: AsyncSession
    ) -> None:
        found = await get_latest_content_hash(session, "dtek", Region.KYIV)

        assert found is None

    async def test_returns_the_hash_of_the_newest_snapshot(
        self, session: AsyncSession
    ) -> None:
        await add_schedule(session, make_schedule(queues={"1.1": day_slots((1, 2))}))
        newest = make_schedule(queues={"1.1": day_slots((3, 4))})
        await add_schedule(session, newest)

        found = await get_latest_content_hash(session, "dtek", Region.KYIV)

        assert found == newest.fingerprint()

    async def test_ignores_other_sources_and_regions(
        self, session: AsyncSession
    ) -> None:
        await add_schedule(session, make_schedule(), source="yasno")
        await add_schedule(session, make_schedule(Region.LVIV))

        found = await get_latest_content_hash(session, "dtek", Region.KYIV)

        assert found is None

    async def test_tells_sources_of_one_region_apart(
        self, session: AsyncSession
    ) -> None:
        dtek = make_schedule(queues={"1.1": day_slots((1, 2))})
        yasno = make_schedule(queues={"1.1": day_slots((5, 6))})
        await add_schedule(session, dtek, source="dtek")
        await add_schedule(session, yasno, source="yasno")

        found = await get_latest_content_hash(session, "dtek", Region.KYIV)

        assert found == dtek.fingerprint()


class TestListCurrentCurrentSnapshots:
    async def test_lists_only_the_newest_snapshot_of_each_pair(
        self, session: AsyncSession
    ) -> None:
        await add_schedule(session, make_schedule(queues={"1.1": day_slots((1, 2))}))
        newest = make_schedule(queues={"1.1": day_slots((3, 4))})
        await add_schedule(session, newest)

        rows = await list_current_snapshots(session)

        assert [(row.source, row.region, row.content_hash) for row in rows] == [
            ("dtek", Region.KYIV, newest.fingerprint())
        ]

    async def test_lists_every_source_of_a_region(self, session: AsyncSession) -> None:
        await add_schedule(session, make_schedule(), source="dtek")
        await add_schedule(session, make_schedule(), source="yasno")

        rows = await list_current_snapshots(session)

        assert {row.source for row in rows} == {"dtek", "yasno"}

    async def test_carries_the_last_success_of_the_source(
        self, session: AsyncSession
    ) -> None:
        checked = MOMENT - timedelta(minutes=7)
        await add_schedule(session, make_schedule(), checked_at=checked)

        (row,) = await list_current_snapshots(session)

        assert row.checked_at == checked

    async def test_skips_a_pair_that_was_never_scraped(
        self, session: AsyncSession
    ) -> None:
        await ingest(session, "dtek", make_schedule())

        rows = await list_current_snapshots(session)

        assert rows == []

    async def test_filters_by_regions(self, session: AsyncSession) -> None:
        await add_schedule(session, make_schedule(Region.KYIV))
        await add_schedule(session, make_schedule(Region.LVIV))

        rows = await list_current_snapshots(session, [Region.LVIV])

        assert [row.region for row in rows] == [Region.LVIV]

    async def test_skips_a_pair_whose_source_withdrew_its_schedule(
        self, session: AsyncSession
    ) -> None:
        await add_schedule(session, make_schedule(Region.KYIV), source="dtek")
        await add_schedule(session, make_schedule(Region.KYIV), source="yasno")
        await record_success(session, "dtek", Region.KYIV, MOMENT, withdrawn=True)

        found = await list_current_snapshots(session)

        assert [snapshot.source for snapshot in found] == ["yasno"]

    async def test_a_plain_success_brings_the_withdrawn_pair_back(
        self, session: AsyncSession
    ) -> None:
        await add_schedule(session, make_schedule(Region.KYIV))
        await record_success(session, "dtek", Region.KYIV, MOMENT, withdrawn=True)

        await record_success(session, "dtek", Region.KYIV, MOMENT)

        assert len(await list_current_snapshots(session)) == 1

    async def test_a_failure_keeps_the_withdrawal(self, session: AsyncSession) -> None:
        await add_schedule(session, make_schedule(Region.KYIV))
        await record_success(session, "dtek", Region.KYIV, MOMENT, withdrawn=True)

        await record_failure(session, "dtek", Region.KYIV, MOMENT, "boom")

        assert await list_current_snapshots(session) == []

    async def test_servable_from_drops_snapshots_ending_before_that_day(
        self, session: AsyncSession
    ) -> None:
        await add_schedule(session, make_schedule(Region.KYIV, day=DAY))
        await add_schedule(
            session, make_schedule(Region.LVIV, day=DAY - timedelta(days=1))
        )

        rows = await list_current_snapshots(session, servable_from=DAY)

        assert [row.region for row in rows] == [Region.KYIV]

    async def test_servable_from_keeps_a_snapshot_ending_on_that_day(
        self, session: AsyncSession
    ) -> None:
        await add_schedule(session, make_schedule(day=DAY))

        rows = await list_current_snapshots(session, servable_from=DAY)

        assert len(rows) == 1

    async def test_judges_the_newest_snapshot_not_an_older_one(
        self, session: AsyncSession
    ) -> None:
        yesterday = DAY - timedelta(days=1)
        await add_schedule(session, make_schedule(day=DAY))
        await add_schedule(
            session,
            make_schedule(day=yesterday, queues={"1.1": day_slots((5, 6))}),
        )

        rows = await list_current_snapshots(session, servable_from=DAY)

        assert rows == []


class TestCurrentSnapshot:
    async def test_rows_are_typed_candidates_with_a_region_member(
        self, session: AsyncSession
    ) -> None:
        schedule = make_schedule(Region.LVIV)
        checked = MOMENT - timedelta(minutes=3)
        await add_schedule(session, schedule, checked_at=checked)

        (row,) = await list_current_snapshots(session)

        assert isinstance(row, CurrentSnapshot)
        assert row.region is Region.LVIV
        assert row.source == "dtek"
        assert row.content_hash == schedule.fingerprint()
        assert row.updated_at == schedule.updated_at
        assert row.checked_at == checked

    async def test_last_success_is_none_after_failures_only(
        self, session: AsyncSession
    ) -> None:
        await ingest(session, "dtek", make_schedule())
        await record_failure(session, "dtek", Region.KYIV, MOMENT, "boom")
        await session.commit()

        (row,) = await list_current_snapshots(session)

        assert row.checked_at is None


class TestListSnapshotsByIds:
    async def test_returns_the_named_snapshots_only(
        self, session: AsyncSession
    ) -> None:
        await add_schedule(session, make_schedule(Region.KYIV))
        await add_schedule(session, make_schedule(Region.LVIV))
        (kyiv,) = await list_current_snapshots(session, [Region.KYIV])

        found = await list_snapshots_by_ids(session, [kyiv.snapshot_id])

        assert [snapshot.region for snapshot in found] == [Region.KYIV]

    async def test_returns_nothing_for_unknown_ids(self, session: AsyncSession) -> None:
        found = await list_snapshots_by_ids(session, [999_999])

        assert found == []


class TestLockSourceRegion:
    async def test_a_second_session_on_the_same_pair_waits_for_commit(
        self, engine: AsyncEngine, session: AsyncSession
    ) -> None:
        other = async_sessionmaker(engine)()
        await lock_source_region(session, "dtek", Region.KYIV)

        waiter = asyncio.create_task(lock_source_region(other, "dtek", Region.KYIV))
        await asyncio.sleep(0.3)
        blocked = not waiter.done()
        await session.commit()
        await asyncio.wait_for(waiter, timeout=5)
        await other.close()

        assert blocked

    async def test_a_different_pair_is_not_blocked(
        self, engine: AsyncEngine, session: AsyncSession
    ) -> None:
        async with async_sessionmaker(engine)() as other:
            await lock_source_region(session, "dtek", Region.KYIV)

            await asyncio.wait_for(
                lock_source_region(other, "dtek", Region.LVIV), timeout=5
            )


async def count_snapshots(
    session: AsyncSession, source: str = "dtek", region: Region = Region.KYIV
) -> int:
    statement = select(func.count(ScheduleSnapshot.id)).where(
        ScheduleSnapshot.source == source, ScheduleSnapshot.region == region
    )
    return await session.scalar(statement) or 0


class TestDeleteOldSnapshots:
    async def test_keeps_the_newest_snapshots_and_returns_how_many_went(
        self, session: AsyncSession
    ) -> None:
        await add_history(session, 5)

        removed = await delete_old_snapshots(session, 2)

        assert removed == 3
        assert await count_snapshots(session) == 2

    async def test_the_newest_snapshot_survives(self, session: AsyncSession) -> None:
        await add_history(session, 4)
        newest = await session.scalar(select(func.max(ScheduleSnapshot.id)))

        await delete_old_snapshots(session, 1)

        assert list(await session.scalars(select(ScheduleSnapshot.id))) == [newest]

    async def test_pairs_are_pruned_independently(self, session: AsyncSession) -> None:
        await add_history(session, 4, "dtek", Region.KYIV)
        await add_history(session, 4, "yasno", Region.KYIV)
        await add_history(session, 1, "dtek", Region.LVIV)

        removed = await delete_old_snapshots(session, 2)

        assert removed == 4
        assert await count_snapshots(session, "dtek", Region.KYIV) == 2
        assert await count_snapshots(session, "yasno", Region.KYIV) == 2
        assert await count_snapshots(session, "dtek", Region.LVIV) == 1

    @pytest.mark.parametrize("keep", [3, 10], ids=["equal", "larger"])
    async def test_deletes_nothing_when_keep_covers_the_history(
        self, session: AsyncSession, keep: int
    ) -> None:
        await add_history(session, 3)

        removed = await delete_old_snapshots(session, keep)

        assert removed == 0
        assert await count_snapshots(session) == 3
