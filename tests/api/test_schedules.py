from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.sources import record_success
from app.main import app
from app.regions import Region
from app.utils.dates import now
from tests.support.constants import DAY, MOMENT
from tests.support.database import add_schedule
from tests.support.factories import day_slots, make_schedule

ZEROS = "0" * 48
MORNING = day_slots((2, 4))
TODAY = DAY.isoformat()
TOMORROW = (DAY + timedelta(days=1)).isoformat()


def regions_of(client: TestClient, query: str = "") -> list[str]:
    return [item["region"] for item in client.get(f"/v1/schedules?{query}").json()]


async def test_a_region_answers_both_days_with_tomorrow_unknown_until_published(
    client: TestClient, session: AsyncSession
) -> None:
    await add_schedule(session, make_schedule(Region.ODESA, {"1.1": MORNING}))

    response = client.get("/v1/schedules")

    assert response.status_code == 200
    (odesa,) = response.json()
    assert odesa["region"] == "odeska-oblast"
    assert odesa["source"] == "dtek"
    assert odesa["status"] == "fresh"
    assert odesa["alternatives"] == []
    assert odesa["days"] == {TODAY: {"1.1": MORNING}, TOMORROW: {"1.1": ZEROS}}


async def test_a_published_tomorrow_replaces_the_zeros(
    client: TestClient, session: AsyncSession
) -> None:
    tomorrow = DAY + timedelta(days=1)
    schedule = make_schedule(
        Region.ODESA,
        days={DAY: {"1.1": MORNING}, tomorrow: {"1.1": day_slots((10, 12))}},
    )
    await add_schedule(session, schedule)

    (odesa,) = client.get("/v1/schedules").json()

    assert odesa["days"][TOMORROW] == {"1.1": day_slots((10, 12))}


async def test_updated_at_is_in_kyiv_time(
    client: TestClient, session: AsyncSession
) -> None:
    await add_schedule(session, make_schedule(Region.ODESA))

    (odesa,) = client.get("/v1/schedules").json()

    assert datetime.fromisoformat(odesa["updated_at"]).utcoffset() == MOMENT.utcoffset()


async def test_past_days_and_days_after_tomorrow_are_never_served(
    client: TestClient, session: AsyncSession
) -> None:
    schedule = make_schedule(
        Region.ODESA,
        days={
            DAY - timedelta(days=1): {"1.1": MORNING},
            DAY: {"1.1": MORNING},
            DAY + timedelta(days=2): {"1.1": MORNING},
        },
    )
    await add_schedule(session, schedule)

    (odesa,) = client.get("/v1/schedules").json()

    assert list(odesa["days"]) == [TODAY, TOMORROW]


class TestAfterMidnight:
    """Опівночі «завтра» стає «сьогодні»: момент запиту підмінено, а не годинник."""

    @pytest.fixture
    def after_midnight(self, client: TestClient) -> None:
        # Після `client`, який сам ставить момент тесту; його `teardown` прибирає все.
        app.dependency_overrides[now] = lambda: MOMENT + timedelta(days=1)

    @pytest.mark.usefixtures("after_midnight")
    async def test_the_published_tomorrow_becomes_today(
        self, client: TestClient, session: AsyncSession
    ) -> None:
        schedule = make_schedule(
            Region.ODESA,
            days={DAY: {"1.1": ZEROS}, DAY + timedelta(days=1): {"1.1": MORNING}},
        )
        await add_schedule(session, schedule)

        (odesa,) = client.get("/v1/schedules").json()

        after = DAY + timedelta(days=1)
        assert odesa["days"] == {
            after.isoformat(): {"1.1": MORNING},
            (after + timedelta(days=1)).isoformat(): {"1.1": ZEROS},
        }

    @pytest.mark.usefixtures("after_midnight")
    async def test_a_schedule_that_ended_yesterday_is_no_longer_served(
        self, client: TestClient, session: AsyncSession
    ) -> None:
        await add_schedule(session, make_schedule(Region.ODESA, {"1.1": MORNING}))

        response = client.get("/v1/schedules?region=odeska-oblast")

        assert response.status_code == 404


@pytest.fixture
async def two_regions(session: AsyncSession) -> None:
    await add_schedule(
        session, make_schedule(Region.ODESA, {"1.1": MORNING, "2.1": day_slots()})
    )
    await add_schedule(session, make_schedule(Region.KYIV, {"1.1": MORNING}))


@pytest.mark.usefixtures("two_regions")
class TestFilters:
    def test_regions_are_sorted_by_slug(self, client: TestClient) -> None:
        assert regions_of(client) == ["kyiv", "odeska-oblast"]

    def test_region_narrows_the_list(self, client: TestClient) -> None:
        assert regions_of(client, "region=odeska-oblast") == ["odeska-oblast"]

    def test_several_regions(self, client: TestClient) -> None:
        assert regions_of(client, "region=odeska-oblast&region=kyiv") == [
            "kyiv",
            "odeska-oblast",
        ]

    def test_date_today_returns_only_today(self, client: TestClient) -> None:
        (odesa,) = client.get("/v1/schedules?region=odeska-oblast&date=today").json()

        assert list(odesa["days"]) == [TODAY]

    def test_date_tomorrow_returns_only_zeros_for_every_queue(
        self, client: TestClient
    ) -> None:
        (odesa,) = client.get("/v1/schedules?region=odeska-oblast&date=tomorrow").json()

        assert odesa["days"] == {TOMORROW: {"1.1": ZEROS, "2.1": ZEROS}}

    def test_queue_narrows_the_queues(self, client: TestClient) -> None:
        (odesa,) = client.get("/v1/schedules?region=odeska-oblast&queue=2.1").json()

        assert odesa["days"][TODAY] == {"2.1": day_slots()}

    def test_several_queues(self, client: TestClient) -> None:
        (odesa,) = client.get(
            "/v1/schedules?region=odeska-oblast&queue=1.1&queue=2.1"
        ).json()

        assert list(odesa["days"][TODAY]) == ["1.1", "2.1"]

    def test_queue_applies_across_the_requested_regions(
        self, client: TestClient
    ) -> None:
        found = client.get("/v1/schedules?region=kyiv&region=odeska-oblast&queue=1.1")

        assert [list(item["days"][TODAY]) for item in found.json()] == [
            ["1.1"],
            ["1.1"],
        ]

    def test_duplicate_values_give_the_same_answer(self, client: TestClient) -> None:
        once = client.get("/v1/schedules?region=kyiv&queue=1.1")
        twice = client.get("/v1/schedules?region=kyiv&region=kyiv&queue=1.1&queue=1.1")

        assert twice.json() == once.json()
        assert twice.headers["ETag"] == once.headers["ETag"]


class TestNotFound:
    async def test_nothing_stored_yet(self, client: TestClient) -> None:
        response = client.get("/v1/schedules")

        assert response.status_code == 404
        assert response.json() == {"detail": "No schedules available yet"}

    @pytest.mark.usefixtures("two_regions")
    def test_a_region_without_data_is_named(self, client: TestClient) -> None:
        response = client.get("/v1/schedules?region=lvivska-oblast")

        assert response.status_code == 404
        assert response.json() == {"detail": "No schedule for region: lvivska-oblast."}

    @pytest.mark.usefixtures("two_regions")
    def test_one_missing_region_fails_the_whole_request(
        self, client: TestClient
    ) -> None:
        response = client.get("/v1/schedules?region=kyiv&region=lvivska-oblast")

        assert response.status_code == 404
        assert response.json() == {"detail": "No schedule for region: lvivska-oblast."}

    async def test_a_region_whose_data_ended_yesterday_is_not_served(
        self, client: TestClient, session: AsyncSession
    ) -> None:
        await add_schedule(
            session, make_schedule(Region.ODESA, day=DAY - timedelta(days=1))
        )

        response = client.get("/v1/schedules?region=odeska-oblast")

        assert response.status_code == 404
        assert response.json() == {"detail": "No schedule for region: odeska-oblast."}

    async def test_a_region_with_days_only_beyond_tomorrow_is_named(
        self, client: TestClient, session: AsyncSession
    ) -> None:
        await add_schedule(
            session, make_schedule(Region.ODESA, day=DAY + timedelta(days=5))
        )

        response = client.get("/v1/schedules?region=odeska-oblast")

        assert response.status_code == 404
        assert response.json() == {
            "detail": "No schedule for today or tomorrow in: odeska-oblast."
        }

    async def test_days_only_beyond_tomorrow_without_a_region_filter(
        self, client: TestClient, session: AsyncSession
    ) -> None:
        await add_schedule(
            session, make_schedule(Region.ODESA, day=DAY + timedelta(days=5))
        )

        response = client.get("/v1/schedules")

        assert response.status_code == 404
        assert response.json() == {"detail": "No schedule for today or tomorrow."}

    @pytest.mark.usefixtures("two_regions")
    def test_a_missing_queue_is_named_with_its_region(self, client: TestClient) -> None:
        response = client.get("/v1/schedules?region=odeska-oblast&queue=9.9")

        assert response.status_code == 404
        assert response.json() == {"detail": "Queue not found: odeska-oblast/9.9"}

    @pytest.mark.usefixtures("two_regions")
    def test_a_queue_missing_in_only_one_region_is_reported(
        self, client: TestClient
    ) -> None:
        response = client.get(
            "/v1/schedules?region=kyiv&region=odeska-oblast&queue=2.1"
        )

        assert response.status_code == 404
        assert response.json() == {"detail": "Queue not found: kyiv/2.1"}


class TestValidation:
    @pytest.mark.parametrize(
        "query",
        [
            "queue=1.1",
            "region=atlantis",
            "date=yesterday",
            "date=",
            "region=kyiv&queue=abc",
            "region=",
            "limit=5",
        ],
        ids=[
            "queue-without-region",
            "unknown-region",
            "unsupported-date",
            "empty-date",
            "bad-queue",
            "empty-region",
            "unknown-parameter",
        ],
    )
    def test_bad_parameters_are_422(self, client: TestClient, query: str) -> None:
        assert client.get(f"/v1/schedules?{query}").status_code == 422

    def test_queue_without_region_says_so(self, client: TestClient) -> None:
        response = client.get("/v1/schedules?queue=1.1")

        assert "`queue` requires `region`" in response.text

    @pytest.mark.parametrize("queue", ["1", "1.1", "12", "12.3", "9.9"])
    async def test_real_queue_names_pass_validation(
        self, client: TestClient, queue: str
    ) -> None:
        response = client.get(f"/v1/schedules?region=kyiv&queue={queue}")

        assert response.status_code == 404

    @pytest.mark.parametrize(
        "queue", ["0", "01", "1.", "1.10", ".1", "1.1.1", "100", "a", "1,1", "1 1"]
    )
    async def test_malformed_queue_names_are_rejected(
        self, client: TestClient, queue: str
    ) -> None:
        response = client.get(
            "/v1/schedules", params={"region": "kyiv", "queue": queue}
        )

        assert response.status_code == 422

    def test_a_trailing_slash_is_a_404_not_a_redirect(self, client: TestClient) -> None:
        response = client.get("/v1/schedules/", follow_redirects=False)

        assert response.status_code == 404


class TestSourceChoice:
    async def test_the_priority_source_wins_and_the_rest_are_alternatives(
        self, client: TestClient, session: AsyncSession
    ) -> None:
        await add_schedule(
            session, make_schedule(Region.KYIV, {"1.1": ZEROS}), source="yasno"
        )
        await add_schedule(
            session, make_schedule(Region.KYIV, {"1.1": MORNING}), source="dtek"
        )

        (kyiv,) = client.get("/v1/schedules?region=kyiv").json()

        assert kyiv["source"] == "dtek"
        assert kyiv["days"][TODAY] == {"1.1": MORNING}
        assert [alt["source"] for alt in kyiv["alternatives"]] == ["yasno"]
        assert kyiv["alternatives"][0]["days"][TODAY] == {"1.1": ZEROS}
        assert kyiv["alternatives"][0]["status"] == "fresh"

    async def test_every_source_serves_both_days_with_its_own_grid(
        self, client: TestClient, session: AsyncSession
    ) -> None:
        today, tomorrow = DAY, DAY + timedelta(days=1)
        grids = {
            "dtek": (MORNING, day_slots((10, 12))),
            "yasno-dnem": (MORNING, day_slots((10, 13))),
            "yasno-cek": (day_slots((6, 8)), day_slots((10, 12))),
        }
        for source, (first, second) in grids.items():
            await add_schedule(
                session,
                make_schedule(
                    Region.DNIPROPETROVSK,
                    days={today: {"1.1": first}, tomorrow: {"1.1": second}},
                ),
                source=source,
            )

        (dnipro,) = client.get("/v1/schedules?region=dnipropetrovska-oblast").json()

        served = {dnipro["source"]: dnipro["days"]} | {
            alt["source"]: alt["days"] for alt in dnipro["alternatives"]
        }
        assert list(served) == ["dtek", "yasno-dnem", "yasno-cek"]
        for source, (first, second) in grids.items():
            assert served[source] == {TODAY: {"1.1": first}, TOMORROW: {"1.1": second}}

    async def test_a_withdrawn_source_is_neither_served_nor_an_alternative(
        self, client: TestClient, session: AsyncSession
    ) -> None:
        await add_schedule(
            session, make_schedule(Region.KYIV, {"1.1": ZEROS}), source="yasno"
        )
        await add_schedule(
            session, make_schedule(Region.KYIV, {"1.1": MORNING}), source="dtek"
        )
        await record_success(session, "dtek", Region.KYIV, MOMENT, withdrawn=True)
        await session.commit()

        (kyiv,) = client.get("/v1/schedules?region=kyiv").json()

        assert kyiv["source"] == "yasno"
        assert kyiv["alternatives"] == []

    async def test_a_region_with_every_source_withdrawn_is_a_404(
        self, client: TestClient, session: AsyncSession
    ) -> None:
        await add_schedule(session, make_schedule(Region.KYIV))
        await record_success(session, "dtek", Region.KYIV, MOMENT, withdrawn=True)
        await session.commit()

        assert client.get("/v1/schedules?region=kyiv").status_code == 404
        assert client.get("/v1/queues?region=kyiv").status_code == 404

    async def test_a_fresh_source_beats_a_stale_one_of_higher_priority(
        self, client: TestClient, session: AsyncSession, stale_check: datetime
    ) -> None:
        await add_schedule(
            session, make_schedule(Region.KYIV), source="dtek", checked_at=stale_check
        )
        await add_schedule(session, make_schedule(Region.KYIV), source="yasno")

        (kyiv,) = client.get("/v1/schedules?region=kyiv").json()

        assert kyiv["source"] == "yasno"
        assert kyiv["status"] == "fresh"
        assert [(alt["source"], alt["status"]) for alt in kyiv["alternatives"]] == [
            ("dtek", "stale")
        ]

    async def test_sources_outside_the_priority_list_come_last(
        self, client: TestClient, session: AsyncSession
    ) -> None:
        await add_schedule(session, make_schedule(Region.KYIV), source="mirror")
        await add_schedule(session, make_schedule(Region.KYIV), source="yasno")

        (kyiv,) = client.get("/v1/schedules?region=kyiv").json()

        assert kyiv["source"] == "yasno"
        assert [alt["source"] for alt in kyiv["alternatives"]] == ["mirror"]

    async def test_equal_priority_prefers_the_newest_snapshot(
        self, client: TestClient, session: AsyncSession
    ) -> None:
        await add_schedule(session, make_schedule(Region.KYIV), source="first")
        await add_schedule(session, make_schedule(Region.KYIV), source="second")

        (kyiv,) = client.get("/v1/schedules?region=kyiv").json()

        assert kyiv["source"] == "second"

    async def test_only_the_stale_source_is_still_served_as_stale(
        self, client: TestClient, session: AsyncSession, stale_check: datetime
    ) -> None:
        await add_schedule(session, make_schedule(Region.KYIV), checked_at=stale_check)

        (kyiv,) = client.get("/v1/schedules?region=kyiv").json()

        assert kyiv["status"] == "stale"
        assert kyiv["alternatives"] == []


class TestEtag:
    async def test_it_changes_when_the_data_changes(
        self, client: TestClient, session: AsyncSession
    ) -> None:
        await add_schedule(session, make_schedule(Region.KYIV, {"1.1": MORNING}))
        before = client.get("/v1/schedules").headers["ETag"]

        await add_schedule(session, make_schedule(Region.KYIV, {"1.1": day_slots()}))

        assert client.get("/v1/schedules").headers["ETag"] != before

    async def test_it_ignores_a_routine_check_that_found_nothing_new(
        self, client: TestClient, session: AsyncSession
    ) -> None:
        await add_schedule(session, make_schedule(Region.KYIV))
        before = client.get("/v1/schedules").headers["ETag"]

        await add_schedule(session, make_schedule(Region.KYIV))

        assert client.get("/v1/schedules").headers["ETag"] == before

    async def test_it_changes_when_the_region_becomes_stale(
        self, client: TestClient, session: AsyncSession, stale_check: datetime
    ) -> None:
        await add_schedule(session, make_schedule(Region.KYIV))
        before = client.get("/v1/schedules").headers["ETag"]

        await record_success(session, "dtek", Region.KYIV, stale_check)
        await session.commit()

        assert client.get("/v1/schedules").headers["ETag"] != before

    async def test_it_differs_per_requested_day_and_queue(
        self, client: TestClient, session: AsyncSession
    ) -> None:
        await add_schedule(session, make_schedule(Region.KYIV, {"1.1": MORNING}))

        tags = {
            client.get(f"/v1/schedules?{query}").headers["ETag"]
            for query in ("", "date=today", "date=tomorrow", "region=kyiv&queue=1.1")
        }

        assert len(tags) == 4
