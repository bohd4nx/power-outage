import logging

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.exceptions import RETRY_AFTER_SECONDS
from app.database import SessionDep
from app.sources import worker_is_alive
from app.utils.dates import Moment

logger = logging.getLogger(__name__)

router = APIRouter()


def down_response(content: dict[str, str]) -> JSONResponse:
    return JSONResponse(
        status_code=503,
        content=content,
        headers={"Retry-After": str(RETRY_AFTER_SECONDS)},
    )


# Також HEAD: моніторинг доступності перевіряє саме ним.
@router.api_route(
    "/health", methods=["GET", "HEAD"], include_in_schema=False, response_model=None
)
async def health(session: SessionDep, moment: Moment) -> dict[str, str] | JSONResponse:
    """503, коли база недоступна або воркер мовчить довше за `stale_after`."""
    try:
        await session.execute(text("SELECT 1"))
        worker_alive = await worker_is_alive(session, moment)
    except SQLAlchemyError, OSError:
        logger.exception("database unreachable")
        return down_response({"status": "down"})
    if not worker_alive:
        logger.error("no source was checked recently")
        return down_response({"status": "down", "worker": "stalled"})
    return {"status": "ok"}
