from typing import Annotated

from fastapi import APIRouter, Query, Response
from pydantic_core import to_json

from app.api.errors import RESPONSES
from app.database import SessionDep
from app.regions import RegionFilters, RegionInfo
from app.schedules import get_regions
from app.utils.caching import IfNoneMatch, etag_response
from app.utils.dates import Moment

router = APIRouter()


@router.get(
    "/regions",
    tags=["regions"],
    summary="Області, чи є графік і наскільки він свіжий",
    response_model=list[RegionInfo],
    response_description="Усі області: спершу ті, що мають графік, далі за назвою.",
    responses=RESPONSES,
)
async def list_regions(
    session: SessionDep,
    filters: Annotated[RegionFilters, Query()],
    moment: Moment,
    if_none_match: IfNoneMatch = None,
) -> Response:
    """Кожна область України з назвами та інформацією, чи є для неї графік.

    Використовуйте для вибору області та щоб побачити, на що може відповісти
    `/v1/schedules`.

    - `region` — slug, який передається в інші ендпоінти; `name_ua` і `name_en` —
      назви для показу.
    - `status`: `fresh` (перевірено нещодавно), `stale` (повертається останній
      відомий графік, бо сайт оператора деякий час недоступний) або `no_data`
      (графіка немає або оператор заявив, що графіки не діють). `has_schedule`
      дорівнює true, якщо статус не `no_data`.
    - `updated_at` — коли оператор востаннє змінив графік, `checked_at` — коли ми
      востаннє успішно зверталися до оператора.
    - `sources` — провайдери, що мають графік для області, найкращі першими.
      Київ має два провайдери (`dtek`, `yasno`), Дніпропетровська область — три
      (`dtek`, `yasno-dnem`, `yasno-cek`). Харківська
      область має запасне дзеркало (`oeoutagedata`) на випадок, коли сайт оператора
      недоступний.
    - `has_schedule` і `status` фільтрують список, `sort` задає порядок: спершу області
      з графіком (за замовчуванням), за назвою, за slug або найновіше оновлені першими.

    Надішліть `ETag` назад у `If-None-Match`, щоб отримати порожню відповідь `304`, доки
    нічого не змінилося. Він змінюється, коли область отримує дані, оновлюється графік
    чи змінюється статус; `checked_at` до нього не входить, тож `304` може принести
    застарілу мітку перевірки.
    """
    regions = await get_regions(session, moment, filters)
    state = to_json(
        [region.model_dump(mode="json", exclude={"checked_at"}) for region in regions]
    )
    return etag_response(to_json(regions), if_none_match, state)
