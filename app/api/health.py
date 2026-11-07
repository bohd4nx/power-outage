from fastapi import APIRouter
from sqlalchemy import text

from app.database import SessionDep

router = APIRouter()


# Також HEAD: моніторинг доступності перевіряє саме ним.
@router.api_route("/health", methods=["GET", "HEAD"], include_in_schema=False)
async def health(session: SessionDep) -> dict[str, str]:
    await session.execute(text("SELECT 1"))
    return {"status": "ok"}
