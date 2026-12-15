from collections.abc import Callable
from datetime import datetime

from app.database import session_factory
from app.notices import sync_notice
from app.regions import Region
from app.schedules import ingest, prune_history
from app.scrapers.schemas import ScrapeResult
from app.sources import report_check
from app.utils.dates import now


class DatabaseSink:
    """Результат візиту до джерела — графік, оголошення й успішна перевірка — лягає в
    базу однією транзакцією: або все, або нічого. Кожен виклик відкриває власну
    коротку сесію, тож області ніколи не чекають одна одної.
    """

    def __init__(self, clock: Callable[[], datetime] = now) -> None:
        self.clock = clock

    async def store(
        self, source: str, region: Region, result: ScrapeResult
    ) -> bool | None:
        async with session_factory() as session:
            changed = (
                None
                if result.schedule is None
                else await ingest(session, source, result.schedule, dated=result.dated)
            )
            moment = self.clock()
            await sync_notice(session, source, region, result.notice, moment)
            await report_check(
                session, source, region, moment, withdrawn=result.withdrawn
            )
            await session.commit()
        return changed

    async def fail(self, source: str, region: Region, error: str) -> None:
        async with session_factory() as session:
            await report_check(session, source, region, self.clock(), error)
            await session.commit()

    async def prune(self) -> int:
        async with session_factory() as session:
            removed = await prune_history(session)
            await session.commit()
        return removed
