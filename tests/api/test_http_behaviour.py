from datetime import datetime, time, timedelta

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.sources import record_success
from app.main import app
from app.notices import NoticeKind
from app.regions import Region
from app.utils.dates import TIMEZONE, now
from tests.support.constants import DAY, MOMENT
from tests.support.database import add_notice, add_schedule
from tests.support.factories import day_slots, make_schedule

CACHE_CONTROL = "public, max-age=30"
CONDITIONAL_PATHS = ["/v1/regions", "/v1/notices", "/v1/schedules?region=kyiv"]
CACHED_PATHS = [*CONDITIONAL_PATHS, "/v1/schedules/now?region=kyiv&queue=1.1"]
ALL_PATHS = [*CACHED_PATHS, "/v1/queues?region=kyiv"]


@pytest.fixture
async def seeded(session: AsyncSession) -> None:
    await add_schedule(session, make_schedule(Region.KYIV))
    await add_notice(session, Region.KYIV)


class TestConditionalGet:
    @pytest.mark.usefixtures("seeded")
    @pytest.mark.parametrize("path", CONDITIONAL_PATHS)
    def test_a_matching_etag_gives_an_empty_304(
        self, client: TestClient, path: str
    ) -> None:
        etag = client.get(path).headers["ETag"]

        response = client.get(path, headers={"If-None-Match": etag})

        assert response.status_code == 304
        assert response.content == b""
        assert response.headers["ETag"] == etag
        assert response.headers["Cache-Control"] == CACHE_CONTROL

    @pytest.mark.usefixtures("seeded")
    @pytest.mark.parametrize(
        "header",
        ["{etag}", "W/{etag}", "*", '"other", {etag}', '"other",W/{etag}'],
        ids=["strong", "weak", "wildcard", "in-list", "weak-in-list"],
    )
    def test_every_form_of_a_matching_validator_is_accepted(
        self, client: TestClient, header: str
    ) -> None:
        etag = client.get("/v1/regions").headers["ETag"]

        response = client.get(
            "/v1/regions", headers={"If-None-Match": header.format(etag=etag)}
        )

        assert response.status_code == 304

    @pytest.mark.usefixtures("seeded")
    @pytest.mark.parametrize("path", CONDITIONAL_PATHS)
    def test_a_different_etag_gives_the_full_body(
        self, client: TestClient, path: str
    ) -> None:
        response = client.get(path, headers={"If-None-Match": '"stale"'})

        assert response.status_code == 200
        assert response.content

    @pytest.mark.usefixtures("seeded")
    def test_a_304_for_one_filter_is_not_reused_for_another(
        self, client: TestClient
    ) -> None:
        etag = client.get("/v1/notices").headers["ETag"]

        response = client.get(
            "/v1/notices?kind=emergency", headers={"If-None-Match": etag}
        )

        assert response.status_code == 200


class TestEtagChanges:
    async def test_regions_etag_changes_when_a_region_gets_data(
        self, client: TestClient, session: AsyncSession
    ) -> None:
        before = client.get("/v1/regions").headers["ETag"]

        await add_schedule(session, make_schedule(Region.KYIV))

        assert client.get("/v1/regions").headers["ETag"] != before

    async def test_regions_etag_changes_when_a_region_becomes_stale(
        self, client: TestClient, session: AsyncSession
    ) -> None:
        await add_schedule(session, make_schedule(Region.KYIV))
        before = client.get("/v1/regions").headers["ETag"]

        await record_success(session, "dtek", Region.KYIV, MOMENT.replace(year=2020))
        await session.commit()

        assert client.get("/v1/regions").headers["ETag"] != before

    async def test_regions_etag_ignores_a_newer_successful_check(
        self, client: TestClient, session: AsyncSession
    ) -> None:
        await add_schedule(session, make_schedule(Region.KYIV))
        before = client.get("/v1/regions").headers["ETag"]

        await record_success(
            session, "dtek", Region.KYIV, MOMENT + timedelta(minutes=1)
        )
        await session.commit()

        assert client.get("/v1/regions").headers["ETag"] == before

    async def test_notices_etag_changes_with_a_new_notice(
        self, client: TestClient, session: AsyncSession
    ) -> None:
        before = client.get("/v1/notices").headers["ETag"]

        await add_notice(session, Region.KYIV, [NoticeKind.EMERGENCY])

        assert client.get("/v1/notices").headers["ETag"] != before


class TestNowEtag:
    """`/now` зберігає ETag, поки стан черги той самий, хоч поле `at` щоразу інше."""

    PATH = "/v1/schedules/now?region=kyiv&queue=1.1"
    BASE = datetime.combine(DAY, time(10, 0), tzinfo=TIMEZONE)

    @pytest.fixture(autouse=True)
    async def seeded_now(self, client: TestClient, session: AsyncSession) -> None:
        schedule = make_schedule(
            queues={"1.1": day_slots((12, 14)), "1.2": day_slots((15, 16))}
        )
        await add_schedule(session, schedule, checked_at=self.BASE)
        await add_schedule(
            session,
            make_schedule(Region.LVIV, {"1.1": day_slots((12, 14))}),
            checked_at=self.BASE,
        )
        self.at(self.BASE)

    @staticmethod
    def at(moment: datetime) -> None:
        app.dependency_overrides[now] = lambda: moment

    def test_the_response_has_an_etag_and_cache_control(
        self, client: TestClient
    ) -> None:
        response = client.get(self.PATH)

        assert response.headers["ETag"].startswith('"')
        assert response.headers["Cache-Control"] == CACHE_CONTROL

    @pytest.mark.parametrize("shift", [timedelta(seconds=20), timedelta(minutes=29)])
    def test_the_etag_stays_while_the_state_is_the_same(
        self, client: TestClient, shift: timedelta
    ) -> None:
        first = client.get(self.PATH)

        self.at(self.BASE + shift)
        later = client.get(self.PATH)

        assert later.headers["ETag"] == first.headers["ETag"]
        assert later.json()["at"] != first.json()["at"]

    def test_a_repeat_request_at_another_moment_gets_a_304(
        self, client: TestClient
    ) -> None:
        etag = client.get(self.PATH).headers["ETag"]

        self.at(self.BASE + timedelta(minutes=5))
        response = client.get(self.PATH, headers={"If-None-Match": etag})

        assert response.status_code == 304
        assert response.content == b""
        assert response.headers["ETag"] == etag

    def test_the_etag_changes_when_the_slot_state_changes(
        self, client: TestClient
    ) -> None:
        before = client.get(self.PATH)

        self.at(self.BASE + timedelta(hours=2, minutes=10))
        after = client.get(self.PATH)

        assert before.json()["power"] == "on"
        assert after.json()["power"] == "off"
        assert after.headers["ETag"] != before.headers["ETag"]

    def test_a_changed_state_gives_the_full_body_with_the_current_moment(
        self, client: TestClient
    ) -> None:
        etag = client.get(self.PATH).headers["ETag"]
        moment = self.BASE + timedelta(hours=2, minutes=10)

        self.at(moment)
        response = client.get(self.PATH, headers={"If-None-Match": etag})

        assert response.status_code == 200
        assert datetime.fromisoformat(response.json()["at"]) == moment

    async def test_a_new_schedule_changes_the_etag(
        self, client: TestClient, session: AsyncSession
    ) -> None:
        before = client.get(self.PATH).headers["ETag"]

        schedule = make_schedule(queues={"1.1": day_slots((13, 14))})
        await add_schedule(session, schedule, checked_at=self.BASE)

        assert client.get(self.PATH).headers["ETag"] != before

    def test_queues_have_their_own_etags(self, client: TestClient) -> None:
        first = client.get(self.PATH).headers["ETag"]

        second = client.get("/v1/schedules/now?region=kyiv&queue=1.2").headers["ETag"]

        assert first != second

    def test_regions_have_their_own_etags(self, client: TestClient) -> None:
        kyiv = client.get(self.PATH).headers["ETag"]

        lviv = client.get("/v1/schedules/now?region=lvivska-oblast&queue=1.1").headers[
            "ETag"
        ]

        assert kyiv != lviv


class TestCacheControl:
    @pytest.mark.usefixtures("seeded")
    @pytest.mark.parametrize("path", CACHED_PATHS)
    def test_the_response_may_be_cached_by_nginx_for_a_short_time(
        self, client: TestClient, path: str
    ) -> None:
        assert client.get(path).headers["Cache-Control"] == CACHE_CONTROL

    @pytest.mark.usefixtures("seeded")
    @pytest.mark.parametrize("path", CONDITIONAL_PATHS)
    def test_a_successful_response_carries_an_etag(
        self, client: TestClient, path: str
    ) -> None:
        assert client.get(path).headers["ETag"].startswith('"')

    @pytest.mark.usefixtures("seeded")
    def test_the_queues_response_is_cacheable_with_an_etag(
        self, client: TestClient
    ) -> None:
        response = client.get("/v1/queues?region=kyiv")

        assert response.headers["ETag"]
        assert response.headers["Cache-Control"] == CACHE_CONTROL


class TestHead:
    @pytest.mark.usefixtures("seeded")
    @pytest.mark.parametrize("path", ALL_PATHS)
    def test_head_mirrors_the_get_headers_without_a_body(
        self, client: TestClient, path: str
    ) -> None:
        got = client.get(path)

        head = client.head(path)

        assert head.status_code == 200
        assert head.content == b""
        assert head.headers.get("ETag") == got.headers.get("ETag")
        assert head.headers.get("Cache-Control") == got.headers.get("Cache-Control")
        assert head.headers["Content-Type"] == got.headers["Content-Type"]

    @pytest.mark.usefixtures("seeded")
    def test_head_honours_if_none_match(self, client: TestClient) -> None:
        etag = client.get("/v1/regions").headers["ETag"]

        head = client.head("/v1/regions", headers={"If-None-Match": etag})

        assert head.status_code == 304

    def test_head_of_a_missing_resource_is_a_404(self, client: TestClient) -> None:
        assert client.head("/v1/schedules?region=kyiv").status_code == 404


class TestCors:
    def test_any_origin_may_read_and_sees_the_etag(self, client: TestClient) -> None:
        response = client.get("/v1/regions", headers={"Origin": "https://example.org"})

        assert response.headers["Access-Control-Allow-Origin"] == "*"
        assert response.headers["Access-Control-Expose-Headers"] == "ETag"

    def test_a_preflight_for_reading_is_allowed(self, client: TestClient) -> None:
        response = preflight(client, "GET")

        assert response.status_code == 200
        assert response.headers["Access-Control-Allow-Origin"] == "*"
        assert response.headers["Access-Control-Allow-Methods"] == "GET, HEAD"

    @pytest.mark.parametrize("method", ["POST", "PUT", "DELETE", "PATCH"])
    def test_a_preflight_for_writing_is_refused(
        self, client: TestClient, method: str
    ) -> None:
        assert preflight(client, method).status_code == 400


def preflight(client: TestClient, method: str) -> Response:
    return client.options(
        "/v1/regions",
        headers={
            "Origin": "https://example.org",
            "Access-Control-Request-Method": method,
        },
    )


class TestGzip:
    def test_a_body_over_a_kilobyte_is_compressed(self, client: TestClient) -> None:
        response = client.get("/v1/regions", headers={"Accept-Encoding": "gzip"})

        assert response.headers["Content-Encoding"] == "gzip"
        assert len(response.json()) > 1

    def test_a_small_body_is_sent_as_is(self, client: TestClient) -> None:
        response = client.get("/v1/notices", headers={"Accept-Encoding": "gzip"})

        assert "Content-Encoding" not in response.headers

    def test_nothing_is_compressed_for_a_client_that_does_not_ask(
        self, client: TestClient
    ) -> None:
        response = client.get("/v1/regions", headers={"Accept-Encoding": "identity"})

        assert "Content-Encoding" not in response.headers

    def test_compression_does_not_change_the_etag(self, client: TestClient) -> None:
        plain = client.get("/v1/regions", headers={"Accept-Encoding": "identity"})
        packed = client.get("/v1/regions", headers={"Accept-Encoding": "gzip"})

        assert packed.headers["ETag"] == plain.headers["ETag"]
