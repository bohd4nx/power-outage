from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.notices import Notice, NoticeFilters, NoticeKind, get_notices, sync_notice
from app.regions import Region
from app.sources import stale_after
from tests.support.constants import DAY, MOMENT
from tests.support.database import add_notice


def notice(
    region: Region = Region.KYIV,
    kinds: tuple[NoticeKind, ...] = (NoticeKind.SCHEDULED,),
    text: str = "Діють відключення.",
) -> Notice:
    return Notice(region=region, kinds=list(kinds), text=text, applies_on=DAY)


class TestSyncNotice:
    async def test_stores_the_notice(self, session: AsyncSession) -> None:
        await sync_notice(session, "dtek", Region.KYIV, notice(), MOMENT)

        (found,) = await get_notices(session, NoticeFilters(), MOMENT)

        assert found.region is Region.KYIV
        assert found.kinds == [NoticeKind.SCHEDULED]

    async def test_none_clears_the_stored_notice(self, session: AsyncSession) -> None:
        await sync_notice(session, "dtek", Region.KYIV, notice(), MOMENT)

        await sync_notice(session, "dtek", Region.KYIV, None, MOMENT)

        assert await get_notices(session, NoticeFilters(), MOMENT) == []

    async def test_since_stays_while_the_wording_is_the_same(
        self, session: AsyncSession
    ) -> None:
        await sync_notice(session, "dtek", Region.KYIV, notice(), MOMENT)
        (first,) = await get_notices(session, NoticeFilters(), MOMENT)

        await sync_notice(session, "dtek", Region.KYIV, notice(), MOMENT)

        (again,) = await get_notices(session, NoticeFilters(), MOMENT)
        assert again.since == first.since

    async def test_since_moves_when_the_wording_changes(
        self, session: AsyncSession
    ) -> None:
        await sync_notice(session, "dtek", Region.KYIV, notice(), MOMENT)
        (first,) = await get_notices(session, NoticeFilters(), MOMENT)

        await sync_notice(
            session,
            "dtek",
            Region.KYIV,
            notice(text="Інший текст."),
            MOMENT + timedelta(minutes=1),
        )

        (changed,) = await get_notices(session, NoticeFilters(), MOMENT)
        assert changed.since > first.since


class TestGetNotices:
    async def test_orders_by_severity_then_region(self, session: AsyncSession) -> None:
        await add_notice(session, Region.LVIV, [NoticeKind.SCHEDULED])
        await add_notice(session, Region.KYIV, [NoticeKind.SCHEDULED])
        await add_notice(session, Region.ODESA, [NoticeKind.EMERGENCY])
        await add_notice(session, Region.VOLYN, [NoticeKind.OTHER])

        found = await get_notices(session, NoticeFilters(), MOMENT)

        assert [item.region for item in found] == [
            Region.ODESA,
            Region.KYIV,
            Region.LVIV,
            Region.VOLYN,
        ]

    async def test_the_most_urgent_kind_of_a_notice_decides_its_rank(
        self, session: AsyncSession
    ) -> None:
        await add_notice(session, Region.KYIV, [NoticeKind.ACCIDENT])
        await add_notice(
            session, Region.ODESA, [NoticeKind.SCHEDULED, NoticeKind.EMERGENCY]
        )

        found = await get_notices(session, NoticeFilters(), MOMENT)

        assert [item.region for item in found] == [Region.ODESA, Region.KYIV]

    async def test_filters_by_region_and_kind(self, session: AsyncSession) -> None:
        await add_notice(session, Region.KYIV, [NoticeKind.SCHEDULED])
        await add_notice(session, Region.LVIV, [NoticeKind.EMERGENCY])
        await add_notice(session, Region.ODESA, [NoticeKind.EMERGENCY])

        found = await get_notices(
            session,
            NoticeFilters(
                region=[Region.LVIV, Region.KYIV], kind=[NoticeKind.EMERGENCY]
            ),
            MOMENT,
        )

        assert [item.region for item in found] == [Region.LVIV]

    async def test_hides_the_notice_of_a_source_silent_for_too_long(
        self, session: AsyncSession
    ) -> None:
        silent = MOMENT - stale_after() - timedelta(minutes=1)
        await add_notice(session, Region.KYIV, seen_at=silent)
        await add_notice(session, Region.LVIV)

        found = await get_notices(session, NoticeFilters(), MOMENT)

        assert [item.region for item in found] == [Region.LVIV]

    async def test_keeps_the_notice_seen_just_within_the_limit(
        self, session: AsyncSession
    ) -> None:
        recent = MOMENT - stale_after() + timedelta(minutes=1)
        await add_notice(session, Region.KYIV, seen_at=recent)

        found = await get_notices(session, NoticeFilters(), MOMENT)

        assert len(found) == 1

    async def test_hides_the_notice_about_a_past_day(
        self, session: AsyncSession
    ) -> None:
        await add_notice(session, Region.KYIV, applies_on=DAY - timedelta(days=1))
        await add_notice(session, Region.LVIV, applies_on=DAY)
        await add_notice(session, Region.ODESA, applies_on=DAY + timedelta(days=1))

        found = await get_notices(session, NoticeFilters(), MOMENT)

        assert sorted(item.region.value for item in found) == [
            "lvivska-oblast",
            "odeska-oblast",
        ]
