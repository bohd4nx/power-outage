from sqlalchemy import String
from sqlalchemy.engine import Dialect
from sqlalchemy.types import TypeDecorator

from app.regions import Region


class RegionType(TypeDecorator[Region]):
    """Колонка зберігає slug рядком, а код працює з `Region` без ручних `.value`."""

    impl = String(64)
    cache_ok = True

    def process_bind_param(self, value: Region | None, dialect: Dialect) -> str | None:
        return None if value is None else value.value

    def process_result_value(
        self, value: str | None, dialect: Dialect
    ) -> Region | None:
        return None if value is None else Region(value)
