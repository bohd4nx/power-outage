from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.sources import (
    SourceRegion,
    StoredNotice,
    clear_notice,
    list_notices,
    record_failure,
    record_success,
    upsert_notice,
)
from app.notices import NoticeKind
from app.regions import Region
from tests.support.constants import DAY, MOMENT


async def put(
    session: AsyncSession,
    text: str = "Діють відключення.",
    kinds: tuple[NoticeKind, ...] = (NoticeKind.SCHEDULED,),
    region: Region = Region.KYIV,
    source: str = "dtek",
    applies_on: date | None = None,
    seen_at: datetime | None = None,
) -> None:
    await upsert_notice(
        session,
        source=source,
        region=region,
        kinds=kinds,
        text=text,
        content_hash=f"hash:{text}",
        applies_on=applies_on,
        now=seen_at or MOMENT,
    )
    await session.commit()


async def stored(session: AsyncSession) -> list[StoredNotice]:
    return list(await list_notices(session))


class TestUpsertNotice:
    async def test_keeps_first_seen_while_the_text_is_unchanged(
        self, session: AsyncSession
    ) -> None:
        first = MOMENT - timedelta(hours=2)
        later = MOMENT
        await put(session, seen_at=first)

        await put(session, seen_at=later)

        (row,) = await stored(session)
        pair = await session.get(
            SourceRegion, ("dtek", Region.KYIV), populate_existing=True
        )
        assert row.first_seen_at == first
        assert pair is not None
        assert pair.notice_last_seen_at == later

    async def test_moves_first_seen_when_the_text_changes(
        self, session: AsyncSession
    ) -> None:
        first = MOMENT - timedelta(hours=2)
        later = MOMENT
        await put(session, text="Діють відключення.", seen_at=first)

        await put(session, text="Діють екстрені відключення.", seen_at=later)

        (row,) = await stored(session)
        assert row.first_seen_at == later
        assert row.text == "Діють екстрені відключення."

    async def test_overwrites_applies_on_each_time(self, session: AsyncSession) -> None:
        await put(session, applies_on=DAY)

        await put(session, applies_on=DAY + timedelta(days=1))

        (row,) = await stored(session)
        assert row.applies_on == DAY + timedelta(days=1)

    async def test_overwrites_kinds(self, session: AsyncSession) -> None:
        await put(session, kinds=(NoticeKind.SCHEDULED,))

        await put(session, kinds=(NoticeKind.EMERGENCY, NoticeKind.SCHEDULED))

        (row,) = await stored(session)
        assert row.kinds == ["emergency", "scheduled"]

    async def test_keeps_one_row_per_source_and_region(
        self, session: AsyncSession
    ) -> None:
        await put(session, source="dtek")
        await put(session, source="yasno")
        await put(session, source="dtek")

        assert len(await stored(session)) == 2


class TestClearNotice:
    async def test_clears_only_the_named_pair(self, session: AsyncSession) -> None:
        await put(session, source="dtek")
        await put(session, source="yasno")

        await clear_notice(session, "dtek", Region.KYIV)
        await session.commit()

        assert [row.source for row in await stored(session)] == ["yasno"]

    async def test_is_silent_when_there_is_nothing_to_clear(
        self, session: AsyncSession
    ) -> None:
        await clear_notice(session, "dtek", Region.KYIV)

        assert await stored(session) == []


class TestListNotices:
    async def test_orders_by_region_then_source(self, session: AsyncSession) -> None:
        await put(session, region=Region.LVIV, source="dtek")
        await put(session, region=Region.KYIV, source="yasno")
        await put(session, region=Region.KYIV, source="dtek")

        rows = await stored(session)

        assert [(row.region, row.source) for row in rows] == [
            (Region.KYIV, "dtek"),
            (Region.KYIV, "yasno"),
            (Region.LVIV, "dtek"),
        ]

    async def test_filters_by_regions(self, session: AsyncSession) -> None:
        await put(session, region=Region.KYIV)
        await put(session, region=Region.LVIV)

        rows = await list_notices(session, regions=[Region.LVIV])

        assert [row.region for row in rows] == [Region.LVIV]

    async def test_kinds_filter_matches_any_overlapping_kind(
        self, session: AsyncSession
    ) -> None:
        await put(
            session,
            region=Region.KYIV,
            kinds=(NoticeKind.EMERGENCY, NoticeKind.SCHEDULED),
        )
        await put(session, region=Region.LVIV, kinds=(NoticeKind.PLANNED_WORKS,))

        rows = await list_notices(
            session, kinds=[NoticeKind.SCHEDULED, NoticeKind.OTHER]
        )

        assert [row.region for row in rows] == [Region.KYIV]

    async def test_seen_since_drops_notices_not_seen_since_then(
        self, session: AsyncSession
    ) -> None:
        await put(session, region=Region.KYIV, seen_at=MOMENT - timedelta(hours=5))
        await put(session, region=Region.LVIV, seen_at=MOMENT)

        rows = await list_notices(session, seen_since=MOMENT - timedelta(hours=1))

        assert [row.region for row in rows] == [Region.LVIV]

    async def test_empty_filters_mean_all(self, session: AsyncSession) -> None:
        await put(session, region=Region.KYIV, kinds=(NoticeKind.EMERGENCY,))
        await put(session, region=Region.LVIV, kinds=(NoticeKind.SCHEDULED,))

        rows = await list_notices(session, regions=[], kinds=[])

        assert [row.region for row in rows] == [Region.KYIV, Region.LVIV]

    async def test_returns_regions_as_region_members(
        self, session: AsyncSession
    ) -> None:
        await put(session, region=Region.LVIV)

        (row,) = await stored(session)

        assert row.region is Region.LVIV


async def pair_row(session: AsyncSession, source: str = "dtek") -> SourceRegion:
    found = await session.get(
        SourceRegion, (source, Region.KYIV), populate_existing=True
    )
    assert found is not None
    return found


class TestSharedRow:
    async def test_a_new_pair_starts_with_no_failures(
        self, session: AsyncSession
    ) -> None:
        await put(session)

        row = await pair_row(session)

        assert row.consecutive_failures == 0
        assert row.last_success_at is None
        assert row.last_error is None

    async def test_health_and_notice_of_a_pair_live_in_one_row(
        self, session: AsyncSession
    ) -> None:
        await record_failure(session, "dtek", Region.KYIV, MOMENT, "boom")
        await session.commit()

        await put(session)

        row = await pair_row(session)
        assert (row.last_error, row.consecutive_failures) == ("boom", 1)
        assert row.notice_text == "Діють відключення."
        assert await session.scalar(select(func.count()).select_from(SourceRegion)) == 1

    @pytest.mark.parametrize(
        "record",
        [
            pytest.param(
                lambda s, m: record_success(s, "dtek", Region.KYIV, m), id="success"
            ),
            pytest.param(
                lambda s, m: record_failure(s, "dtek", Region.KYIV, m, "boom"),
                id="failure",
            ),
        ],
    )
    async def test_recording_a_check_keeps_the_notice(
        self,
        session: AsyncSession,
        record: Callable[[AsyncSession, datetime], Awaitable[None]],
    ) -> None:
        await put(session)

        await record(session, MOMENT)
        await session.commit()

        (row,) = await stored(session)
        assert row.text == "Діють відключення."

    async def test_clearing_the_notice_keeps_the_health_of_the_pair(
        self, session: AsyncSession
    ) -> None:
        checked = MOMENT
        await record_failure(session, "dtek", Region.KYIV, checked, "boom")
        await put(session)

        await clear_notice(session, "dtek", Region.KYIV)
        await session.commit()

        row = await pair_row(session)
        assert row.notice_text is None
        assert row.notice_kinds is None
        assert row.notice_first_seen_at is None
        assert (row.last_error, row.consecutive_failures) == ("boom", 1)
        assert row.last_checked_at == checked
        assert await stored(session) == []

    async def test_a_cleared_notice_restarts_first_seen_when_it_returns(
        self, session: AsyncSession
    ) -> None:
        first = MOMENT - timedelta(hours=2)
        await put(session, seen_at=first)
        await clear_notice(session, "dtek", Region.KYIV)

        await put(session, seen_at=MOMENT)

        (row,) = await stored(session)
        assert row.first_seen_at > first


class TestSignature:
    async def test_upsert_notice_rejects_positional_arguments(
        self, session: AsyncSession
    ) -> None:
        with pytest.raises(TypeError):
            await upsert_notice(  # type: ignore[call-arg]
                session, "dtek", Region.KYIV, [], "text", "hash", None, MOMENT
            )
