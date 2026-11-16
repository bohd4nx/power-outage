from app.scrapers import ScrapeClient
from tests.unit.scrapers.client.fakes import FakeResponse, FakeSession


class SleepingClient(ScrapeClient):
    """`ScrapeClient`, чиї відступи між спробами лише записуються: тест не чекає."""

    def __init__(self) -> None:
        self.sleeps: list[float] = []
        super().__init__(sleep=self.record)

    async def record(self, delay: float) -> None:
        self.sleeps.append(delay)


def client_with(
    *outcomes: FakeResponse | Exception,
) -> tuple[SleepingClient, FakeSession]:
    session = FakeSession(*outcomes)
    client = SleepingClient()
    client.session = session  # type: ignore[assignment]
    return client, session
