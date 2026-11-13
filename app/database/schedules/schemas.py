from datetime import datetime
from typing import NamedTuple

from app.regions import Region


class CurrentSnapshot(NamedTuple):
    """Найновіший знімок пари (джерело, область) без слотів і час останньої успішної
    перевірки цього джерела.
    """

    snapshot_id: int
    source: str
    region: Region
    content_hash: str
    updated_at: datetime
    checked_at: datetime | None
