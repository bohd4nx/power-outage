from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.sources import record_failure, record_success
from app.regions import Region
from tests.support.constants import DAY, MOMENT
from tests.support.database import add_schedule
from tests.support.factories import make_schedule

ALPHABET_HEAD = [
    "Автономна Республіка Крим",
    "Вінницька область",
    "Волинська область",
    "Дніпропетровська область",
    "Донецька область",
    "Житомирська область",
    "Закарпатська область",
    "Запорізька область",
    "Івано-Франківська область",
    "Київ",
    "Київська область",
    "Кіровоградська область",
    "Луганська область",
    "Львівська область",
]


def by_region(client: TestClient, **params: str) -> dict[str, dict[str, Any]]:
    return {
        item["region"]: item for item in client.get("/v1/regions", params=params).json()
    }


def names(client: TestClient, **params: str) -> list[str]:
    return [item["name_ua"] for item in client.get("/v1/regions", params=params).json()]


async def test_every_region_is_listed_without_data_when_nothing_is_stored(
    client: TestClient,
) -> None:
    response = client.get("/v1/regions")

    assert response.status_code == 200
    assert len(response.json()) == len(Region)
    assert {item["status"] for item in response.json()} == {"no_data"}
    assert not any(item["has_schedule"] for item in response.json())
    assert {item["updated_at"] for item in response.json()} == {None}


async def test_a_region_with_a_fresh_schedule_reports_names_sources_and_times(
    client: TestClient, session: AsyncSession
) -> None:
    await add_schedule(session, make_schedule(Region.ODESA))

    odesa = by_region(client)["odeska-oblast"]

    assert odesa["name_ua"] == "Одеська область"
    assert odesa["name_en"] == "Odesa Oblast"
    assert odesa["has_schedule"] is True
    assert odesa["status"] == "fresh"
    assert odesa["sources"] == ["dtek"]
    assert odesa["updated_at"] is not None
    assert odesa["checked_at"] is not None


async def test_a_region_whose_only_source_withdrew_its_schedule_is_no_data(
    client: TestClient, session: AsyncSession
) -> None:
    await add_schedule(session, make_schedule(Region.ODESA))
    await record_success(session, "dtek", Region.ODESA, MOMENT, withdrawn=True)
    await session.commit()

    odesa = by_region(client)["odeska-oblast"]

    assert (odesa["status"], odesa["has_schedule"], odesa["sources"]) == (
        "no_data",
        False,
        [],
    )


async def test_a_region_not_checked_for_a_while_is_stale(
    client: TestClient, session: AsyncSession, stale_check: datetime
) -> None:
    await add_schedule(session, make_schedule(Region.ODESA), checked_at=stale_check)

    odesa = by_region(client)["odeska-oblast"]

    assert odesa["status"] == "stale"
    assert odesa["has_schedule"] is True


async def test_every_timestamp_is_in_kyiv_time(
    client: TestClient, session: AsyncSession
) -> None:
    await add_schedule(session, make_schedule(Region.ODESA))
    expected = MOMENT.utcoffset()

    odesa = by_region(client)["odeska-oblast"]

    assert datetime.fromisoformat(odesa["updated_at"]).utcoffset() == expected
    assert datetime.fromisoformat(odesa["checked_at"]).utcoffset() == expected


async def test_a_region_with_two_providers_lists_the_best_first(
    client: TestClient, session: AsyncSession
) -> None:
    await add_schedule(session, make_schedule(Region.KYIV), source="yasno")
    await add_schedule(session, make_schedule(Region.KYIV), source="dtek")

    assert by_region(client)["kyiv"]["sources"] == ["dtek", "yasno"]


async def test_a_region_whose_newest_snapshot_ended_yesterday_has_no_schedule(
    client: TestClient, session: AsyncSession
) -> None:
    await add_schedule(
        session, make_schedule(Region.ODESA, day=DAY - timedelta(days=1))
    )

    odesa = by_region(client)["odeska-oblast"]

    assert odesa["has_schedule"] is False
    assert odesa["status"] == "no_data"
    assert odesa["sources"] == []


async def test_a_region_without_schedule_shows_the_last_success_of_any_source(
    client: TestClient, session: AsyncSession
) -> None:
    older = MOMENT - timedelta(hours=2)
    newer = MOMENT - timedelta(hours=1)
    await record_success(session, "dtek", Region.ODESA, older)
    await record_success(session, "yasno", Region.ODESA, newer)
    await record_failure(session, "other", Region.ODESA, MOMENT, "boom")
    await session.commit()

    odesa = by_region(client)["odeska-oblast"]

    assert odesa["has_schedule"] is False
    assert datetime.fromisoformat(odesa["checked_at"]) == newer


async def test_a_region_with_only_failed_checks_has_no_checked_at(
    client: TestClient, session: AsyncSession
) -> None:
    await record_failure(session, "dtek", Region.ODESA, MOMENT, "boom")
    await session.commit()

    odesa = by_region(client)["odeska-oblast"]

    assert odesa["checked_at"] is None


async def test_regions_follow_the_ukrainian_alphabet_not_code_points(
    client: TestClient,
) -> None:
    assert names(client)[: len(ALPHABET_HEAD)] == ALPHABET_HEAD


async def test_regions_with_data_come_first_fresh_before_stale(
    client: TestClient, session: AsyncSession, stale_check: datetime
) -> None:
    await add_schedule(session, make_schedule(Region.KYIV), checked_at=stale_check)
    await add_schedule(session, make_schedule(Region.ODESA))
    await add_schedule(session, make_schedule(Region.LVIV))

    assert names(client)[:3] == ["Львівська область", "Одеська область", "Київ"]


@pytest.fixture
async def mixed(session: AsyncSession, stale_check: datetime) -> None:
    await add_schedule(session, make_schedule(Region.ODESA))
    await add_schedule(session, make_schedule(Region.KYIV), checked_at=stale_check)


@pytest.mark.usefixtures("mixed")
class TestFilters:
    def test_has_schedule_true_keeps_fresh_and_stale(self, client: TestClient) -> None:
        assert names(client, has_schedule="true") == ["Одеська область", "Київ"]

    def test_has_schedule_false_keeps_only_regions_without_data(
        self, client: TestClient
    ) -> None:
        listed = names(client, has_schedule="false")

        assert len(listed) == len(Region) - 2
        assert "Київ" not in listed

    def test_status_fresh(self, client: TestClient) -> None:
        assert names(client, status="fresh") == ["Одеська область"]

    def test_status_stale(self, client: TestClient) -> None:
        assert names(client, status="stale") == ["Київ"]

    def test_status_no_data(self, client: TestClient) -> None:
        assert len(names(client, status="no_data")) == len(Region) - 2

    def test_filters_combine(self, client: TestClient) -> None:
        assert names(client, has_schedule="true", status="fresh") == ["Одеська область"]


@pytest.mark.parametrize(
    "query",
    ["has_schedule=maybe", "status=old", "region=kyiv", "has_schedule="],
    ids=["bad-bool", "bad-status", "unknown-parameter", "empty-value"],
)
async def test_bad_parameters_are_422(client: TestClient, query: str) -> None:
    assert client.get(f"/v1/regions?{query}").status_code == 422


class TestSort:
    async def test_name_ignores_whether_a_region_has_data(
        self, client: TestClient, session: AsyncSession
    ) -> None:
        await add_schedule(session, make_schedule(Region.ODESA))

        assert names(client, sort="name")[: len(ALPHABET_HEAD)] == ALPHABET_HEAD

    async def test_region_orders_by_slug(self, client: TestClient) -> None:
        slugs = [
            item["region"] for item in client.get("/v1/regions?sort=region").json()
        ]

        assert slugs == sorted(slugs)

    async def test_updated_at_puts_the_newest_first_and_no_data_last(
        self, client: TestClient, session: AsyncSession
    ) -> None:
        older = make_schedule(Region.KYIV, updated_at=MOMENT - timedelta(hours=3))
        newer = make_schedule(Region.ODESA, updated_at=MOMENT - timedelta(hours=1))
        await add_schedule(session, older)
        await add_schedule(session, newer)

        found = client.get("/v1/regions?sort=updated_at").json()

        assert [item["region"] for item in found[:2]] == ["odeska-oblast", "kyiv"]
        assert found[-1]["updated_at"] is None

    async def test_an_unknown_sort_is_a_422(self, client: TestClient) -> None:
        assert client.get("/v1/regions?sort=random").status_code == 422
