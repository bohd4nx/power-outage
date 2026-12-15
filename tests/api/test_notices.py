from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.sources import record_success
from app.notices import NoticeKind
from app.regions import Region
from app.sources import stale_after
from tests.support.constants import MOMENT
from tests.support.database import add_notice


def listed(client: TestClient, query: str = "") -> list[tuple[str, list[str]]]:
    response = client.get(f"/v1/notices?{query}")
    return [(item["region"], item["kinds"]) for item in response.json()]


async def test_an_empty_list_is_a_200_never_a_404(client: TestClient) -> None:
    response = client.get("/v1/notices")

    assert response.status_code == 200
    assert response.json() == []


async def test_a_notice_is_kept_while_the_schedule_is_withdrawn(
    client: TestClient, session: AsyncSession
) -> None:
    await add_notice(session, Region.KYIV, [NoticeKind.EMERGENCY])
    await record_success(session, "dtek", Region.KYIV, MOMENT, withdrawn=True)
    await session.commit()

    assert listed(client) == [("kyiv", ["emergency"])]


async def test_a_notice_carries_its_text_kinds_and_a_kyiv_time_since(
    client: TestClient, session: AsyncSession
) -> None:
    await add_notice(session, Region.KYIV, [NoticeKind.EMERGENCY], text="Екстрені.")

    (notice,) = client.get("/v1/notices").json()

    assert notice["region"] == "kyiv"
    assert notice["kinds"] == ["emergency"]
    assert notice["text"] == "Екстрені."
    assert "applies_on" not in notice
    assert datetime.fromisoformat(notice["since"]).utcoffset() == MOMENT.utcoffset()


async def test_the_most_urgent_notices_come_first_then_by_region(
    client: TestClient, session: AsyncSession
) -> None:
    await add_notice(session, Region.ODESA, [NoticeKind.SCHEDULED])
    await add_notice(session, Region.LVIV, [NoticeKind.PLANNED_WORKS])
    await add_notice(session, Region.KYIV, [NoticeKind.OTHER])
    await add_notice(session, Region.SUMY, [NoticeKind.EMERGENCY])
    await add_notice(session, Region.KHARKIV, [NoticeKind.ACCIDENT])
    await add_notice(session, Region.POLTAVA, [NoticeKind.EMERGENCY])

    regions = [region for region, _ in listed(client)]

    assert regions == [
        "poltavska-oblast",
        "sumska-oblast",
        "kharkivska-oblast",
        "lvivska-oblast",
        "odeska-oblast",
        "kyiv",
    ]


async def test_a_notice_is_ranked_by_its_most_urgent_kind(
    client: TestClient, session: AsyncSession
) -> None:
    await add_notice(session, Region.ODESA, [NoticeKind.SCHEDULED])
    await add_notice(session, Region.SUMY, [NoticeKind.SCHEDULED, NoticeKind.EMERGENCY])

    assert [region for region, _ in listed(client)] == [
        "sumska-oblast",
        "odeska-oblast",
    ]


@pytest.fixture
async def several(session: AsyncSession) -> None:
    await add_notice(session, Region.KYIV, [NoticeKind.SCHEDULED])
    await add_notice(session, Region.ODESA, [NoticeKind.EMERGENCY])
    await add_notice(
        session, Region.LVIV, [NoticeKind.PLANNED_WORKS, NoticeKind.SCHEDULED]
    )


@pytest.mark.usefixtures("several")
class TestFilters:
    def test_region(self, client: TestClient) -> None:
        assert listed(client, "region=kyiv") == [("kyiv", ["scheduled"])]

    def test_several_regions(self, client: TestClient) -> None:
        found = listed(client, "region=kyiv&region=odeska-oblast")

        assert [region for region, _ in found] == ["odeska-oblast", "kyiv"]

    def test_kind_matches_any_of_the_notice_kinds(self, client: TestClient) -> None:
        found = listed(client, "kind=scheduled")

        assert [region for region, _ in found] == ["lvivska-oblast", "kyiv"]

    def test_several_kinds_widen_the_match(self, client: TestClient) -> None:
        found = listed(client, "kind=emergency&kind=planned_works")

        assert [region for region, _ in found] == ["odeska-oblast", "lvivska-oblast"]

    def test_region_and_kind_narrow_together(self, client: TestClient) -> None:
        assert listed(client, "region=kyiv&kind=emergency") == []

    def test_duplicate_values_collapse(self, client: TestClient) -> None:
        assert listed(client, "region=kyiv&region=kyiv") == listed(
            client, "region=kyiv"
        )


async def test_a_notice_of_a_silent_source_is_hidden(
    client: TestClient, session: AsyncSession
) -> None:
    await add_notice(
        session, Region.KYIV, seen_at=MOMENT - stale_after() - timedelta(minutes=1)
    )
    await add_notice(session, Region.ODESA)

    assert [region for region, _ in listed(client)] == ["odeska-oblast"]


@pytest.mark.parametrize(
    "query",
    ["region=atlantis", "kind=gossip", "queue=1.1", "kind="],
    ids=["bad-region", "bad-kind", "unknown-parameter", "empty-value"],
)
async def test_bad_parameters_are_422(client: TestClient, query: str) -> None:
    assert client.get(f"/v1/notices?{query}").status_code == 422


class TestSort:
    @pytest.fixture(autouse=True)
    async def seeded(self, session: AsyncSession) -> None:
        await add_notice(
            session,
            Region.LVIV,
            [NoticeKind.SCHEDULED],
            seen_at=MOMENT - timedelta(minutes=5),
        )
        await add_notice(
            session,
            Region.ODESA,
            [NoticeKind.EMERGENCY],
            seen_at=MOMENT - timedelta(minutes=30),
        )
        await add_notice(
            session,
            Region.KYIV,
            [NoticeKind.SCHEDULED],
            seen_at=MOMENT - timedelta(minutes=1),
        )

    def regions(self, client: TestClient, sort: str) -> list[str]:
        return [region for region, _ in listed(client, f"sort={sort}")]

    def test_severity_is_the_default(self, client: TestClient) -> None:
        assert self.regions(client, "severity") == [
            "odeska-oblast",
            "kyiv",
            "lvivska-oblast",
        ]
        assert [r for r, _ in listed(client)] == self.regions(client, "severity")

    def test_region_orders_by_slug(self, client: TestClient) -> None:
        assert self.regions(client, "region") == [
            "kyiv",
            "lvivska-oblast",
            "odeska-oblast",
        ]

    def test_since_puts_the_newest_first(self, client: TestClient) -> None:
        assert self.regions(client, "since") == [
            "kyiv",
            "lvivska-oblast",
            "odeska-oblast",
        ]

    def test_an_unknown_sort_is_a_422(self, client: TestClient) -> None:
        assert client.get("/v1/notices?sort=random").status_code == 422
