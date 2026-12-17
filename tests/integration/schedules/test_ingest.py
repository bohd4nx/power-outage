import asyncio
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.database.schedules import ScheduleSnapshot, get_latest_days
from app.regions import Region
from app.schedules import ingest, prune_history
from app.schedules.constants import SNAPSHOTS_KEPT
from tests.support.constants import DAY, MOMENT
from tests.support.database import add_history
from tests.support.factories import day_slots, make_schedule


async def snapshots(session: AsyncSession) -> list[ScheduleSnapshot]:
    statement = select(ScheduleSnapshot).order_by(ScheduleSnapshot.id)
    return list(await session.scalars(statement))


async def test_the_first_schedule_is_stored(session: AsyncSession) -> None:
    schedule = make_schedule()

    stored = await ingest(session, "dtek", schedule)

    (row,) = await snapshots(session)
    assert stored is True
    assert (row.source, row.region) == ("dtek", Region.KYIV)
    assert row.content_hash == schedule.fingerprint()
    assert row.source_updated_at == schedule.updated_at


async def test_an_identical_schedule_is_not_stored_again(
    session: AsyncSession,
) -> None:
    await ingest(session, "dtek", make_schedule())

    stored = await ingest(session, "dtek", make_schedule())

    assert stored is False
    assert len(await snapshots(session)) == 1


async def test_a_change_of_updated_at_alone_is_not_a_change(
    session: AsyncSession,
) -> None:
    await ingest(session, "dtek", make_schedule(updated_at=MOMENT))

    stored = await ingest(
        session, "dtek", make_schedule(updated_at=MOMENT + timedelta(hours=1))
    )

    assert stored is False


async def test_changed_slots_are_stored_as_a_new_snapshot(
    session: AsyncSession,
) -> None:
    await ingest(session, "dtek", make_schedule(queues={"1.1": day_slots((2, 4))}))

    stored = await ingest(
        session, "dtek", make_schedule(queues={"1.1": day_slots((2, 5))})
    )

    assert stored is True
    assert len(await snapshots(session)) == 2


async def test_returning_to_an_older_schedule_is_stored_again(
    session: AsyncSession,
) -> None:
    first = make_schedule(queues={"1.1": day_slots((2, 4))})
    await ingest(session, "dtek", first)
    await ingest(session, "dtek", make_schedule(queues={"1.1": day_slots((6, 8))}))

    stored = await ingest(session, "dtek", first)

    assert stored is True


async def test_the_last_day_is_the_newest_covered_day(session: AsyncSession) -> None:
    tomorrow = DAY + timedelta(days=1)
    schedule = make_schedule(
        days={DAY: {"1.1": day_slots()}, tomorrow: {"1.1": day_slots((1, 2))}}
    )

    await ingest(session, "dtek", schedule)

    (row,) = await snapshots(session)
    assert row.last_day == tomorrow


async def test_sources_do_not_share_change_detection(session: AsyncSession) -> None:
    await ingest(session, "dtek", make_schedule())

    stored = await ingest(session, "yasno", make_schedule())

    assert stored is True


async def test_the_stored_data_round_trips_the_days(session: AsyncSession) -> None:
    schedule = make_schedule(queues={"1.1": day_slots((2, 4)), "1.2": day_slots()})

    await ingest(session, "dtek", schedule)

    (row,) = await snapshots(session)
    assert row.data == {DAY.isoformat(): schedule.days[DAY]}
    assert await session.scalar(select(func.count(ScheduleSnapshot.id))) == 1


async def test_an_unchanged_ingest_releases_the_pair_lock_when_its_session_closes(
    engine: AsyncEngine, session: AsyncSession
) -> None:
    schedule = make_schedule()
    await ingest(session, "dtek", schedule)
    await session.commit()
    await ingest(session, "dtek", schedule)
    await session.close()

    async with async_sessionmaker(engine)() as other:
        stored = await asyncio.wait_for(ingest(other, "dtek", schedule), timeout=5)

    assert stored is False


async def test_prune_history_keeps_the_configured_number_of_snapshots(
    session: AsyncSession,
) -> None:
    await add_history(session, SNAPSHOTS_KEPT + 4)

    removed = await prune_history(session)

    assert removed == 4
    assert len(await snapshots(session)) == SNAPSHOTS_KEPT


async def test_prune_history_leaves_a_short_history_alone(
    session: AsyncSession,
) -> None:
    await add_history(session, 3)

    removed = await prune_history(session)

    assert removed == 0


async def test_ingest_leaves_the_commit_to_the_caller(
    engine: AsyncEngine, session: AsyncSession
) -> None:
    await ingest(session, "dtek", make_schedule())
    await session.rollback()

    assert await snapshots(session) == []


async def test_an_undated_schedule_that_repeats_the_previous_day_is_not_stored(
    session: AsyncSession,
) -> None:
    yesterday = DAY - timedelta(days=1)
    await ingest(session, "kirovohradoblenergo", make_schedule(day=yesterday))

    stored = await ingest(
        session, "kirovohradoblenergo", make_schedule(day=DAY), dated=False
    )

    assert stored is False
    assert len(await snapshots(session)) == 1


async def test_an_undated_schedule_that_differs_from_the_previous_day_is_stored(
    session: AsyncSession,
) -> None:
    yesterday = DAY - timedelta(days=1)
    await ingest(session, "kirovohradoblenergo", make_schedule(day=yesterday))

    stored = await ingest(
        session,
        "kirovohradoblenergo",
        make_schedule(day=DAY, queues={"1.1": day_slots((8, 10))}),
        dated=False,
    )

    assert stored is True
    assert len(await snapshots(session)) == 2


async def test_the_first_undated_schedule_of_a_source_is_stored(
    session: AsyncSession,
) -> None:
    stored = await ingest(
        session, "kirovohradoblenergo", make_schedule(day=DAY), dated=False
    )

    assert stored is True


async def test_a_dated_schedule_repeating_the_previous_day_is_still_stored(
    session: AsyncSession,
) -> None:
    yesterday = DAY - timedelta(days=1)
    await ingest(session, "dtek", make_schedule(day=yesterday))

    stored = await ingest(session, "dtek", make_schedule(day=DAY))

    assert stored is True


async def test_a_partial_source_keeps_the_neighbouring_day(
    session: AsyncSession,
) -> None:
    today = make_schedule()
    (day,) = today.days
    next_day = today.model_copy(
        update={"days": {day + timedelta(days=1): today.days[day]}}
    )
    await ingest(session, "chernihivoblenergo", today, partial=True)

    await ingest(session, "chernihivoblenergo", next_day, partial=True)

    latest = await get_latest_days(session, "chernihivoblenergo", today.region)
    assert latest is not None
    assert list(latest) == [day.isoformat(), (day + timedelta(days=1)).isoformat()]
