from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.regions import Region
from app.utils.dates import start_of_day
from tests.support.constants import DAY, MOMENT
from tests.support.database import add_schedule
from tests.support.factories import day_slots, make_schedule

TOMORROW = DAY + timedelta(days=1)
ZEROS = "0" * 48


def at_tomorrow(hours: float) -> datetime:
    return start_of_day(TOMORROW) + timedelta(hours=hours)


def get_now(client: TestClient, queue: str = "1.1") -> dict[str, str | None]:
    body: dict[str, str | None] = client.get(
        f"/v1/schedules/now?region=kyiv&queue={queue}"
    ).json()
    return body


async def add_days(
    session: AsyncSession, today_slots: str, tomorrow_slots: str
) -> None:
    schedule = make_schedule(
        Region.KYIV,
        days={DAY: {"1.1": today_slots}, TOMORROW: {"1.1": tomorrow_slots}},
    )
    await add_schedule(session, schedule)


async def test_power_is_on_and_the_next_outage_is_tomorrow(
    client: TestClient, session: AsyncSession
) -> None:
    await add_days(session, day_slots(), day_slots((2, 4)))

    body = get_now(client)

    assert body["region"] == "kyiv"
    assert body["queue"] == "1.1"
    assert body["source"] == "dtek"
    assert body["status"] == "fresh"
    assert body["power"] == "on"
    assert datetime.fromisoformat(str(body["changes_at"])) == at_tomorrow(2)
    assert datetime.fromisoformat(str(body["next_outage_start"])) == at_tomorrow(2)
    assert datetime.fromisoformat(str(body["next_outage_end"])) == at_tomorrow(4)


async def test_power_is_off_and_it_changes_back_with_no_further_outage(
    client: TestClient, session: AsyncSession
) -> None:
    await add_days(session, "2" * 48, day_slots())

    body = get_now(client)

    assert body["power"] == "off"
    assert datetime.fromisoformat(str(body["changes_at"])) == at_tomorrow(0)
    assert body["next_outage_start"] is None
    assert body["next_outage_end"] is None


async def test_power_is_unknown_and_the_first_known_slot_is_the_change(
    client: TestClient, session: AsyncSession
) -> None:
    await add_days(session, ZEROS, day_slots((2, 4)))

    body = get_now(client)

    assert body["power"] == "unknown"
    assert datetime.fromisoformat(str(body["changes_at"])) == at_tomorrow(0)
    assert datetime.fromisoformat(str(body["next_outage_start"])) == at_tomorrow(2)


async def test_an_unpublished_tomorrow_gives_no_changes(
    client: TestClient, session: AsyncSession
) -> None:
    await add_schedule(session, make_schedule(Region.KYIV, {"1.1": day_slots()}))

    body = get_now(client)

    assert body["power"] == "on"
    assert body["changes_at"] is None
    assert body["next_outage_start"] is None
    assert body["next_outage_end"] is None


async def test_every_timestamp_carries_the_kyiv_offset(
    client: TestClient, session: AsyncSession
) -> None:
    await add_days(session, day_slots(), day_slots((2, 4)))
    expected = MOMENT.utcoffset()

    body = get_now(client)

    for field in ("at", "changes_at", "next_outage_start", "next_outage_end"):
        assert datetime.fromisoformat(str(body[field])).utcoffset() == expected


async def test_a_stale_source_is_reported_as_stale(
    client: TestClient, session: AsyncSession, stale_check: datetime
) -> None:
    await add_schedule(session, make_schedule(Region.KYIV), checked_at=stale_check)

    assert get_now(client)["status"] == "stale"


async def test_the_answer_may_be_cached_only_briefly(
    client: TestClient, session: AsyncSession
) -> None:
    await add_schedule(session, make_schedule(Region.KYIV))

    response = client.get("/v1/schedules/now?region=kyiv&queue=1.1")

    assert response.headers["Cache-Control"] == "public, max-age=30"


class TestErrors:
    async def test_an_existing_region_with_a_missing_queue_is_named(
        self, client: TestClient, session: AsyncSession
    ) -> None:
        await add_schedule(session, make_schedule(Region.KYIV))

        response = client.get("/v1/schedules/now?region=kyiv&queue=9.9")

        assert response.status_code == 404
        assert response.json() == {"detail": "Queue not found: kyiv/9.9"}

    async def test_a_region_without_a_schedule_is_a_404(
        self, client: TestClient
    ) -> None:
        response = client.get("/v1/schedules/now?region=kyiv&queue=1.1")

        assert response.status_code == 404
        assert response.json() == {"detail": "No schedule for region: kyiv."}

    @pytest.mark.parametrize(
        "path",
        [
            "/v1/schedules/now?region=kyiv",
            "/v1/schedules/now?region=kyiv&queue=abc",
            "/v1/schedules/now?region=atlantis&queue=1.1",
            "/v1/schedules/now?region=kyiv&queue=1.1&date=today",
        ],
        ids=["queue-required", "bad-queue", "unknown-region", "unknown-parameter"],
    )
    def test_bad_requests_are_422(self, client: TestClient, path: str) -> None:
        assert client.get(path).status_code == 422
