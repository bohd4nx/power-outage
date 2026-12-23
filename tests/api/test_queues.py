from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.regions import Region
from tests.support.constants import DAY
from tests.support.database import add_schedule
from tests.support.factories import day_slots, make_schedule


async def test_queues_are_sorted_numerically_not_alphabetically(
    client: TestClient, session: AsyncSession
) -> None:
    queues = dict.fromkeys(["10.1", "2.1", "1.2", "1.1", "11.1"], day_slots())
    await add_schedule(session, make_schedule(Region.KYIV, queues))

    response = client.get("/v1/queues?region=kyiv")

    assert response.status_code == 200
    assert response.json() == {
        "region": "kyiv",
        "source": "dtek",
        "queues": ["1.1", "1.2", "2.1", "10.1", "11.1"],
    }


async def test_queues_without_sub_queues_are_sorted_before_sub_queues_of_the_next(
    client: TestClient, session: AsyncSession
) -> None:
    queues = dict.fromkeys(["2", "10", "1"], day_slots())
    await add_schedule(session, make_schedule(Region.CHERNIVTSI, queues))

    assert client.get("/v1/queues?region=chernivetska-oblast").json()["queues"] == [
        "1",
        "2",
        "10",
    ]


async def test_queues_come_from_the_best_source(
    client: TestClient, session: AsyncSession
) -> None:
    await add_schedule(
        session, make_schedule(Region.KYIV, {"9.9": day_slots()}), source="yasno"
    )
    await add_schedule(
        session, make_schedule(Region.KYIV, {"1.1": day_slots()}), source="dtek"
    )

    body = client.get("/v1/queues?region=kyiv").json()

    assert body["source"] == "dtek"
    assert body["queues"] == ["1.1"]


async def test_a_region_without_a_schedule_is_a_404(client: TestClient) -> None:
    response = client.get("/v1/queues?region=kyiv")

    assert response.status_code == 404
    assert response.json() == {"detail": "No schedule for region: kyiv."}


async def test_a_region_whose_data_ended_yesterday_is_a_404(
    client: TestClient, session: AsyncSession
) -> None:
    await add_schedule(session, make_schedule(Region.KYIV, day=DAY - timedelta(days=1)))

    assert client.get("/v1/queues?region=kyiv").status_code == 404


async def test_an_unknown_region_is_422(client: TestClient) -> None:
    assert client.get("/v1/queues?region=atlantis").status_code == 422
