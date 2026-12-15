from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.regions import Region
from app.sources import report_check, stale_after
from tests.support.constants import MOMENT


def listed(client: TestClient, query: str = "") -> list[dict[str, object]]:
    response = client.get(f"/v1/sources?{query}")
    assert response.status_code == 200
    items: list[dict[str, object]] = response.json()
    return items


async def test_no_checks_is_an_empty_200(client: TestClient) -> None:
    assert listed(client) == []


async def test_a_successful_source_is_ok(
    client: TestClient, session: AsyncSession
) -> None:
    await report_check(session, "dtek", Region.KYIV, MOMENT)
    await session.commit()

    [item] = listed(client)

    assert item["source"] == "dtek"
    assert item["region"] == "kyiv"
    assert item["status"] == "ok"
    assert item["consecutive_failures"] == 0
    assert item["schedule_withdrawn"] is False


async def test_a_recent_failure_after_a_success_is_failing(
    client: TestClient, session: AsyncSession
) -> None:
    await report_check(session, "dtek", Region.KYIV, MOMENT - timedelta(minutes=15))
    await report_check(session, "dtek", Region.KYIV, MOMENT, "boom")
    await session.commit()

    [item] = listed(client)

    assert item["status"] == "failing"
    assert item["consecutive_failures"] == 1


async def test_no_success_within_the_window_is_stale(
    client: TestClient, session: AsyncSession
) -> None:
    await report_check(
        session, "dtek", Region.KYIV, MOMENT - stale_after() - timedelta(minutes=1)
    )
    await report_check(session, "dtek", Region.KYIV, MOMENT, "boom")
    await session.commit()

    [item] = listed(client)

    assert item["status"] == "stale"


async def test_a_source_that_never_succeeded_is_stale_and_has_no_success_time(
    client: TestClient, session: AsyncSession
) -> None:
    await report_check(session, "dtek", Region.KYIV, MOMENT, "boom")
    await session.commit()

    [item] = listed(client)

    assert item["status"] == "stale"
    assert item["last_success_at"] is None


async def test_the_error_text_is_never_exposed(
    client: TestClient, session: AsyncSession
) -> None:
    await report_check(session, "dtek", Region.KYIV, MOMENT, "https://internal/x")
    await session.commit()

    assert "internal" not in client.get("/v1/sources").text


async def test_regions_filter_and_order(
    client: TestClient, session: AsyncSession
) -> None:
    for source, region in (
        ("yasno", Region.KYIV),
        ("dtek", Region.KYIV),
        ("dtek", Region.ODESA),
    ):
        await report_check(session, source, region, MOMENT)
    await session.commit()

    assert [(i["source"], i["region"]) for i in listed(client)] == [
        ("dtek", "kyiv"),
        ("yasno", "kyiv"),
        ("dtek", "odeska-oblast"),
    ]
    assert [i["region"] for i in listed(client, "region=odeska-oblast")] == [
        "odeska-oblast"
    ]


async def test_an_unknown_region_is_a_422(client: TestClient) -> None:
    assert client.get("/v1/sources?region=nope").status_code == 422


async def test_sort_puts_the_worst_sources_first(
    client: TestClient, session: AsyncSession
) -> None:
    await report_check(session, "dtek", Region.KYIV, MOMENT)
    await report_check(session, "yasno", Region.KYIV, MOMENT - timedelta(minutes=30))
    await report_check(session, "yasno", Region.KYIV, MOMENT, "boom")
    await report_check(session, "dtek", Region.ODESA, MOMENT, "boom")
    await session.commit()

    found = [
        (i["source"], i["region"], i["status"]) for i in listed(client, "sort=status")
    ]

    assert found == [
        ("dtek", "odeska-oblast", "stale"),
        ("yasno", "kyiv", "failing"),
        ("dtek", "kyiv", "ok"),
    ]


async def test_sort_by_last_success_puts_the_oldest_first(
    client: TestClient, session: AsyncSession
) -> None:
    await report_check(session, "dtek", Region.KYIV, MOMENT)
    await report_check(session, "dtek", Region.ODESA, MOMENT - timedelta(minutes=20))
    await session.commit()

    regions = [i["region"] for i in listed(client, "sort=last_success_at")]

    assert regions == ["odeska-oblast", "kyiv"]


async def test_sort_by_source_groups_by_the_operator(
    client: TestClient, session: AsyncSession
) -> None:
    for source, region in (("yasno", Region.KYIV), ("dtek", Region.ODESA)):
        await report_check(session, source, region, MOMENT)
    await session.commit()

    assert [i["source"] for i in listed(client, "sort=source")] == ["dtek", "yasno"]
