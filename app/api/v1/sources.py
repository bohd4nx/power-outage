from typing import Annotated

from fastapi import APIRouter, Query, Response
from pydantic_core import to_json

from app.api.errors import RESPONSES
from app.database import SessionDep
from app.sources import SourceFilters, SourceStatus, get_sources
from app.utils.caching import IfNoneMatch, etag_response
from app.utils.dates import Moment

router = APIRouter()


@router.get(
    "/sources",
    tags=["sources"],
    summary="Стан джерел даних за областями",
    response_model=list[SourceStatus],
    response_description="Один запис на пару (джерело, область), за областю й назвою.",
    responses=RESPONSES,
)
async def list_sources(
    session: SessionDep,
    filters: Annotated[SourceFilters, Query()],
    moment: Moment,
    if_none_match: IfNoneMatch = None,
) -> Response:
    """Коли й чи вдало ми востаннє звертались до кожного джерела.

    Допомагає зрозуміти, чому область має статус `stale` чи `no_data`: джерело, що
    перестало відповідати, видно тут раніше, ніж воно позначить область застарілою.

    - `status`: `ok`, `failing` (остання перевірка невдала) або `stale` (успішної
      перевірки не було понад три цикли збору).
    - `region` звужує вибірку; повторіть параметр, щоб вказати декілька областей.
    - `sort` задає порядок: за областю (за замовчуванням), за джерелом, найгірші першими
      (`status`) або найдавніший успіх першим (`last_success_at`).
    - Тексту помилок немає: вони містять внутрішні адреси й лишаються в логах.
    - **Порожній список — нормальна відповідь**, поки воркер нічого не перевіряв.

    Надішліть `ETag` назад у `If-None-Match`, щоб отримати порожню відповідь `304`, доки
    нічого не змінилося.
    """
    return etag_response(
        to_json(await get_sources(session, filters, moment)), if_none_match
    )
