from datetime import datetime

from pydantic import Field, TypeAdapter

from app.scrapers import AliasedModel
from app.scrapers.dtek import DtekFact


class MirrorFile(AliasedModel):
    """Файл однієї області: графік у форматі ДТЕК і коли автор дзеркала востаннє його
    оновив (`update` усередині `fact` належить оператору й тут ненадійний).
    """

    last_updated: datetime = Field(alias="lastUpdated")
    fact: DtekFact


FILE_ADAPTER = TypeAdapter(MirrorFile)
