import asyncio
from typing import Any

import pytest
from curl_cffi.requests.exceptions import ConnectionError as CurlConnectionError

from app.scrapers import ScrapeClient, SourceBlockedError, SourceUnavailableError
from app.scrapers.client.constants import ATTEMPTS, BACKOFF_MAX
from tests.unit.scrapers.client.conftest import client_with
from tests.unit.scrapers.client.fakes import FakeResponse, FakeSession

URL = "https://example.test/page"


def contains_data(text: str) -> bool:
    return "data" in text


class TestRequestText:
    async def test_returns_the_body_without_sleeping(self) -> None:
        client, session = client_with(FakeResponse(text="data"))

        body = await client.request_text("GET", URL, contains_data)

        assert body == "data"
        assert len(session.calls) == 1
        assert client.sleeps == []

    async def test_retries_a_server_error_with_backoff(self) -> None:
        client, session = client_with(FakeResponse(503), FakeResponse(text="data"))

        body = await client.request_text("GET", URL, contains_data)

        assert body == "data"
        assert len(session.calls) == 2
        assert len(client.sleeps) == 1
        assert 0.5 <= client.sleeps[0] <= 1.0

    async def test_honours_retry_after_of_throttling(self) -> None:
        client, _ = client_with(FakeResponse(429, retry_after="7"), FakeResponse())

        await client.request_text("GET", URL, lambda _: True)

        assert client.sleeps == [7]

    async def test_retry_after_zero_retries_at_once_instead_of_backing_off(
        self,
    ) -> None:
        client, _ = client_with(FakeResponse(429, retry_after="0"), FakeResponse())

        await client.request_text("GET", URL, lambda _: True)

        assert client.sleeps == [0]

    async def test_caps_a_huge_retry_after(self) -> None:
        client, _ = client_with(FakeResponse(429, retry_after="3600"), FakeResponse())

        await client.request_text("GET", URL, lambda _: True)

        assert client.sleeps == [BACKOFF_MAX]

    async def test_gives_up_as_unavailable_after_all_attempts(self) -> None:
        client, session = client_with(*[FakeResponse(502)] * ATTEMPTS)

        with pytest.raises(SourceUnavailableError, match="HTTP 502"):
            await client.request_text("GET", URL, lambda _: True)

        assert len(session.calls) == ATTEMPTS
        assert len(client.sleeps) == ATTEMPTS - 1

    @pytest.mark.parametrize("status", [404, 410, 401], ids=str)
    async def test_a_client_error_fails_at_once(self, status: int) -> None:
        client, session = client_with(FakeResponse(status))

        with pytest.raises(SourceUnavailableError, match=f"HTTP {status}"):
            await client.request_text("GET", URL, lambda _: True)

        assert len(session.calls) == 1
        assert client.sleeps == []

    async def test_a_persistent_403_is_blocked_not_unavailable(self) -> None:
        client, session = client_with(*[FakeResponse(403)] * ATTEMPTS)

        with pytest.raises(SourceBlockedError, match="HTTP 403"):
            await client.request_text("GET", URL, lambda _: True)

        assert len(session.calls) == ATTEMPTS

    async def test_a_403_that_clears_up_returns_the_data(self) -> None:
        client, _ = client_with(FakeResponse(403), FakeResponse(text="data"))

        assert await client.request_text("GET", URL, contains_data) == "data"

    async def test_a_200_with_an_invalid_body_is_a_waf_challenge(self) -> None:
        client, session = client_with(*[FakeResponse(text="challenge")] * ATTEMPTS)

        with pytest.raises(SourceBlockedError, match="WAF"):
            await client.request_text("GET", URL, contains_data)

        assert len(session.calls) == ATTEMPTS

    async def test_a_challenge_followed_by_data_succeeds(self) -> None:
        client, _ = client_with(
            FakeResponse(text="challenge"), FakeResponse(text="data")
        )

        assert await client.request_text("GET", URL, contains_data) == "data"

    async def test_a_network_error_is_retried(self) -> None:
        client, session = client_with(CurlConnectionError("reset"), FakeResponse())

        await client.request_text("GET", URL, lambda _: True)

        assert len(session.calls) == 2

    async def test_a_persistent_network_error_is_unavailable(self) -> None:
        client, _ = client_with(*[CurlConnectionError("reset")] * ATTEMPTS)

        with pytest.raises(SourceUnavailableError, match="reset"):
            await client.request_text("GET", URL, lambda _: True)


class TestGetBytes:
    async def test_returns_a_body_with_the_signature(self) -> None:
        client, _ = client_with(FakeResponse(content=b"\x89PNG-data"))

        assert await client.get_bytes(URL, signature=b"\x89PNG") == b"\x89PNG-data"

    async def test_a_challenge_page_is_retried_then_blocked(self) -> None:
        client, session = client_with(
            *[FakeResponse(content=b"<html>challenge</html>")] * ATTEMPTS
        )

        with pytest.raises(SourceBlockedError):
            await client.get_bytes(URL, signature=b"\x89PNG")

        assert len(session.calls) == ATTEMPTS


class TestHelpers:
    async def test_get_page_requires_the_marker(self) -> None:
        client, session = client_with(
            *[FakeResponse(text="<html>captcha</html>")] * ATTEMPTS
        )

        with pytest.raises(SourceBlockedError):
            await client.get_page(URL, "schedule-table")

        assert {method for method, _, _ in session.calls} == {"GET"}

    async def test_get_page_returns_a_page_with_the_marker(self) -> None:
        client, _ = client_with(FakeResponse(text="<div id=schedule-table>"))

        assert "schedule-table" in await client.get_page(URL, "schedule-table")

    async def test_get_json_rejects_html(self) -> None:
        client, _ = client_with(*[FakeResponse(text="<html>")] * ATTEMPTS)

        with pytest.raises(SourceBlockedError):
            await client.get_json(URL)

    async def test_get_json_returns_a_document(self) -> None:
        client, _ = client_with(FakeResponse(text='{"a": 1}'))

        assert await client.get_json(URL) == '{"a": 1}'

    async def test_post_text_sends_form_and_headers_through_the_retry_logic(
        self,
    ) -> None:
        client, session = client_with(FakeResponse(503), FakeResponse(text="data"))

        body = await client.post_text(
            URL, {"a": 1}, {"X-Requested-With": "x"}, is_valid=lambda _: True
        )

        assert body == "data"
        assert session.calls[-1] == (
            "POST",
            URL,
            {"data": {"a": 1}, "headers": {"X-Requested-With": "x"}},
        )

    async def test_post_text_retries_a_body_its_check_rejects(self) -> None:
        client, session = client_with(
            FakeResponse(text="<p>captcha</p>"), FakeResponse(text="<p>data</p>")
        )

        body = await client.post_text(URL, {}, is_valid=lambda text: "data" in text)

        assert body == "<p>data</p>"
        assert len(session.calls) == 2

    async def test_post_json_rejects_a_body_that_is_not_json(self) -> None:
        client, session = client_with(*[FakeResponse(text="<p>captcha</p>")] * ATTEMPTS)

        with pytest.raises(SourceBlockedError):
            await client.post_json(URL, {"a": 1})

        assert {method for method, _, _ in session.calls} == {"POST"}

    async def test_post_json_returns_a_document(self) -> None:
        client, _ = client_with(FakeResponse(text="[1]"))

        assert await client.post_json(URL, {"a": 1}) == "[1]"


class TestLifecycle:
    async def test_closes_the_session_on_exit(self) -> None:
        session = FakeSession()
        client = ScrapeClient()
        client.session = session  # type: ignore[assignment]

        async with client:
            assert not session.closed

        assert session.closed


class TestRequestBudget:
    async def test_a_site_that_never_answers_fails_as_unavailable(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("app.scrapers.client.service.REQUEST_BUDGET", 0.01)
        client, session = client_with()

        async def hang(method: str, url: str, **options: Any) -> FakeResponse:
            await asyncio.Event().wait()
            raise AssertionError("unreachable")

        session.request = hang  # type: ignore[method-assign]

        with pytest.raises(SourceUnavailableError, match="no answer in"):
            await client.get_json(URL)


class TestSlowSource:
    async def test_a_get_json_budget_and_timeout_reach_the_request(self) -> None:
        client, session = client_with(FakeResponse(text="[]"))

        await client.get_json(URL, attempt_timeout=75, budget=100)

        assert session.calls[0][2]["timeout"] == 75

    async def test_the_budget_of_a_call_replaces_the_default(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        client, session = client_with()

        async def hang(method: str, url: str, **options: Any) -> FakeResponse:
            await asyncio.Event().wait()
            raise AssertionError("unreachable")

        session.request = hang  # type: ignore[method-assign]

        with pytest.raises(SourceUnavailableError, match=r"no answer in 0\.01s"):
            await client.get_json(URL, budget=0.01)
