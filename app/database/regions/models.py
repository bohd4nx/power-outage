from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base
from app.database.types import RegionType
from app.regions import Region


class RegionRow(Base):
    """Довідник областей: slug (як у `Region`) і назви, які бачить клієнт. Інші таблиці
    посилаються на нього зовнішнім ключем.
    """

    __tablename__ = "regions"

    slug: Mapped[Region] = mapped_column(RegionType, primary_key=True)
    name_ua: Mapped[str] = mapped_column(String(128))
    name_en: Mapped[str] = mapped_column(String(128))
