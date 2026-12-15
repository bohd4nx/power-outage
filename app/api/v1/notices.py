from typing import Annotated

from fastapi import APIRouter, Query, Response
from pydantic_core import to_json

from app.api.errors import RESPONSES
from app.database import SessionDep
from app.notices import NoticeFilters, NoticeResponse, get_notices
from app.utils.caching import IfNoneMatch, etag_response
from app.utils.dates import Moment

router = APIRouter()


@router.get(
    "/notices",
    tags=["notices"],
    summary="Оголошення про відключення, що діють (бета)",
    response_model=list[NoticeResponse],
    response_description="Поточні оголошення: найтерміновіші першими, далі за областю.",
    responses=RESPONSES,
)
async def list_notices(
    session: SessionDep,
    filters: Annotated[NoticeFilters, Query()],
    moment: Moment,
    if_none_match: IfNoneMatch = None,
) -> Response:
    """Загальнообласне оголошення, яке оператор показує зараз, і про що воно.

    **Бета: користуйтеся на власний ризик.** Розділ у тестуванні, формулювання й поля
    можуть змінитися без попередження.

    Оператор оголошує, які відключення діють: **стабілізаційні** (за
    опублікованим графіком), **екстрені** (раптові, за рішенням Укренерго, без
    графіка), **аварійні** (відмова обладнання), **мережеві обмеження** (відключення
    поза графіком там, де мережа не витримує навантаження), **планові
    роботи** (технічне обслуговування). Одне оголошення може охоплювати декілька
    видів, наприклад екстрені відключення в одних районах і стабілізаційні в решті.

    - Без параметрів повертаються всі чинні оголошення. Якщо область покривають
      декілька джерел (Київ, Дніпропетровська область), для неї може бути
      декілька оголошень. Оголошення джерела, яке не відповідало довше за три
      цикли збору, не повертається, як і оголошення про минулу добу.
    - `region` звужує області, `kind` залишає оголошення, що охоплюють хоча б
      один із вказаних видів. Повторіть параметр, щоб вказати декілька значень.
    - `sort` задає порядок: найтерміновіші першими (за замовчуванням), за областю або
      найновіші першими (`since`).
    - **Порожній список — нормальна відповідь**: для вибірки немає жодного
      чинного оголошення. На відміну від `/v1/schedules`, це ніколи не `404`.
    - Оголошення загальнообласні. Відключення за окремими адресами не
      охоплюються.

    Надішліть `ETag` назад у `If-None-Match`, щоб отримати порожню відповідь `304`, доки
    нічого не змінилося.
    """
    return etag_response(
        to_json(await get_notices(session, filters, moment)),
        if_none_match,
    )
