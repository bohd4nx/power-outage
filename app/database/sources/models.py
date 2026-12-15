from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, String, Text, false
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base
from app.database.types import RegionType
from app.regions import Region


class SourceRegion(Base):
    """Стан джерела для однієї області: перевірки, ознака знятого графіка
    (`schedule_withdrawn`) та оголошення, яке воно показує зараз (поля `notice_*`
    порожні, коли оголошення немає).
    """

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
    schedule_withdrawn: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false()
    )

    notice_kinds: Mapped[list[str] | None] = mapped_column(ARRAY(String(32)))
    notice_text: Mapped[str | None] = mapped_column(Text)
    notice_hash: Mapped[str | None] = mapped_column(String(64))
    notice_applies_on: Mapped[date | None] = mapped_column(Date)
    notice_first_seen_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    notice_last_seen_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
