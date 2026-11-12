from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.database.regions.models import RegionRow


async def list_regions(session: AsyncSession) -> list[RegionRow]:
    """Області разом зі станом їхніх джерел одним запитом."""
    statement = select(RegionRow).options(joinedload(RegionRow.sources))
    return list((await session.scalars(statement)).unique())
