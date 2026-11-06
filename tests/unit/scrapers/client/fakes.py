import asyncio
from typing import Any


class FakeResponse:
    def __init__(
        self,
        status_code: int = 200,
        text: str = "ok",
        retry_after: str | None = None,
        content: bytes = b"",
    ) -> None:
        self.status_code = status_code
        self.text = text
        self.content = content
        self.headers = {"Retry-After": retry_after} if retry_after else {}


class FakeSession:
    """Заготовлені відповіді по черзі; виняток піднімається, а не повертається."""

    def __init__(self, *outcomes: FakeResponse | Exception) -> None:
        self.outcomes = list(outcomes)
        self.calls: list[tuple[str, str, dict[str, Any]]] = []
        self.closed = False

    async def request(self, method: str, url: str, **options: Any) -> FakeResponse:
        self.calls.append((method, url, options))
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    async def close(self) -> None:
        self.closed = True


class GatedSession:
    """Запити з `gated` стоять у сесії, доки тест не відкриє `gate`; `reached`
    спрацьовує, коли одночасно в польоті `target` запитів.
    """

    def __init__(
        self,
        target: int,
        gated: set[str],
        scripted: dict[str, list[FakeResponse]] | None = None,
    ) -> None:
        self.target = target
        self.gated = gated
        self.scripted = scripted or {}
        self.gate = asyncio.Event()
        self.reached = asyncio.Event()
        self.in_flight = 0
        self.peak = 0
        self.started: list[str] = []

    async def request(self, method: str, url: str, **options: Any) -> FakeResponse:
        self.started.append(url)
        self.in_flight += 1
        self.peak = max(self.peak, self.in_flight)
        if self.in_flight >= self.target:
            self.reached.set()
        try:
            if url in self.gated:
                await self.gate.wait()
        finally:
            self.in_flight -= 1
        queued = self.scripted.get(url)
        return queued.pop(0) if queued else FakeResponse()

    async def close(self) -> None:
        pass
