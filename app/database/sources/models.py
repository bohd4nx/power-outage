from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base
from app.database.types import RegionType
from app.regions import Region


class SourceRegion(Base):
    """Стан перевірок джерела для однієї області."""

    __tablename__ = "source_regions"

    source: Mapped[str] = mapped_column(String(32), primary_key=True)
    region: Mapped[Region] = mapped_column(
        RegionType, ForeignKey("regions.slug", ondelete="RESTRICT"), primary_key=True
    )
    last_checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    consecutive_failures: Mapped[int] = mapped_column(default=0)
