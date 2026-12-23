import asyncio
from collections.abc import Awaitable, Callable

from app.scrapers import ScrapeClient
from app.scrapers.client.constants import PER_HOST_REQUESTS
from tests.unit.scrapers.client.fakes import FakeResponse, GatedSession

HOST = "https://one.test"
OTHER_HOST = "https://two.test"
GUARD = 1


def client_over(
    session: GatedSession, sleep: Callable[[float], Awaitable[None]] = asyncio.sleep
) -> ScrapeClient:
    client = ScrapeClient(sleep=sleep)
    client.session = session  # type: ignore[assignment]
    return client


async def settle() -> None:
    """Віддає керування циклу, щоб усі задачі, які можуть рушити, рушили."""
    for _ in range(20):
        await asyncio.sleep(0)


def fetch(client: ScrapeClient, url: str) -> asyncio.Task[str]:
    return asyncio.create_task(client.request_text("GET", url, lambda _: True))


async def test_requests_to_one_host_are_limited_in_flight() -> None:
    urls = [f"{HOST}/{number}" for number in range(PER_HOST_REQUESTS + 1)]
    session = GatedSession(PER_HOST_REQUESTS, gated=set(urls))
    client = client_over(session)
    tasks = [fetch(client, url) for url in urls]

    await asyncio.wait_for(session.reached.wait(), GUARD)
    await settle()
    waiting = len(session.started)
    session.gate.set()
    await asyncio.gather(*tasks)

    assert waiting == PER_HOST_REQUESTS
    assert session.peak == PER_HOST_REQUESTS
    assert len(session.started) == len(urls)


async def test_another_host_is_not_held_by_a_busy_one() -> None:
    busy = [f"{HOST}/{number}" for number in range(PER_HOST_REQUESTS)]
    other = f"{OTHER_HOST}/page"
    session = GatedSession(PER_HOST_REQUESTS + 1, gated={*busy, other})
    client = client_over(session)
    tasks = [fetch(client, url) for url in (*busy, other)]

    await asyncio.wait_for(session.reached.wait(), GUARD)
    session.gate.set()
    await asyncio.gather(*tasks)

    assert session.peak == PER_HOST_REQUESTS + 1


async def test_a_request_waiting_out_a_backoff_does_not_hold_a_place() -> None:
    backing_off = asyncio.Event()
    resume = asyncio.Event()

    async def blocked_sleep(delay: float) -> None:
        backing_off.set()
        await resume.wait()

    retried = f"{HOST}/retried"
    busy = [f"{HOST}/{number}" for number in range(PER_HOST_REQUESTS)]
    session = GatedSession(
        PER_HOST_REQUESTS,
        gated=set(busy),
        scripted={retried: [FakeResponse(503), FakeResponse()]},
    )
    client = client_over(session, blocked_sleep)
    retrying = fetch(client, retried)
    await asyncio.wait_for(backing_off.wait(), GUARD)
    tasks = [fetch(client, url) for url in busy]

    await asyncio.wait_for(session.reached.wait(), GUARD)
    session.gate.set()
    resume.set()
    await asyncio.gather(retrying, *tasks)

    assert session.peak == PER_HOST_REQUESTS
