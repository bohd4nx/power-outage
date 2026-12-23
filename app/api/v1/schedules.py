from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query, Response
from pydantic_core import to_json

from app.api.errors import NOT_FOUND, RESPONSES
from app.database import SessionDep
from app.regions import Region
from app.schedules import (
    CurrentSnapshot,
    QueueFilters,
    QueueOutlook,
    RegionFilter,
    RegionQueues,
    RegionScheduleResponse,
    ScheduleFilters,
    find_schedules,
    get_current_snapshots,
    get_queue_outlook,
    list_region_queues,
    require_served,
    snapshot_status,
)
from app.utils.caching import (
    IfNoneMatch,
    cacheable_json,
    etag_matches,
    etag_response,
    make_etag,
    not_modified,
)
from app.utils.dates import Moment

router = APIRouter()


def schedules_etag(
    filters: ScheduleFilters,
    current: Mapping[Region, Sequence[CurrentSnapshot]],
    moment: datetime,
) -> str:
    """Те, від чого залежить тіло: доба, запит і знімки з їхньою актуальністю."""
    parts = [
        f"{region}:{found.source}:{found.content_hash}:{snapshot_status(found, moment)}"
        for region, snapshots in current.items()
        for found in snapshots
    ]
    return make_etag(
        str(moment.date()), filters.date or "", ",".join(sorted(filters.queue)), *parts
    )


@router.get(
    "/schedules",
    tags=["schedules"],
    summary="Графіки відключень",
    response_model=list[RegionScheduleResponse],
    response_description="Один запис на область, для кожної доби — проміжки її черг.",
    responses={**RESPONSES, **NOT_FOUND},
)
async def list_schedules(
    session: SessionDep,
    filters: Annotated[ScheduleFilters, Query()],
    moment: Moment,
    if_none_match: IfNoneMatch = None,
) -> Response:
    """Графіки відключень на **сьогодні й завтра**.

    Кожен запис — область: `days` зіставляє дату з чергами, а чергу — з її добою
    з 48 символів (один символ на 30 хвилин від 00:00 за київським часом: `0`
    невідомо, `1` є світло, `2` немає світла). `status` показує, чи графік
    `fresh`, чи це останній відомий `stale`.

    - Без параметрів повертається кожна область, що має графік, на обидві доби.
    - `region` звужує області, а `queue` — їхні черги; `queue` потребує `region`.
      Повторіть параметр, щоб вказати декілька значень.
    - `date` — `today` або `tomorrow` (нічого іншого); пропустіть, щоб отримати
      обидві доби.
    - Область із графіком завжди повертає кожну запитану добу. Поки оператор
      не опублікував завтра, завтра для кожної черги — **самі нулі** (`0` =
      невідомо), тож нулі означають «не опубліковано», а не «світло є». Минулі
      доби не повертаються.

    Запит того, чого немає, — це `404`, де `detail` називає відсутнє: область без
    даних на сьогодні чи завтра або черга, якої в області немає. Що доступно,
    дивіться в `/v1/regions`. Запит може називати декілька областей чи черг; якщо
    бодай однієї немає, увесь запит — `404`.

    Надішліть `ETag` назад у `If-None-Match`, щоб отримати порожню відповідь `304`, доки
    нічого не змінилося. ETag також змінюється опівночі та коли область стає `stale`.
    """
    current = await get_current_snapshots(session, filters.region or None, moment)

    require_served(current, filters.region)

    etag = schedules_etag(filters, current, moment)
    if etag_matches(if_none_match, etag):
        return not_modified(etag)

    body = await find_schedules(session, filters, current, moment)
    return cacheable_json(to_json(body), etag)


@router.get(
    "/queues",
    tags=["schedules"],
    summary="Черги області",
    response_model=RegionQueues,
    response_description="Імена черг, за якими область має графік.",
    responses={**RESPONSES, **NOT_FOUND},
)
async def region_queues(
    session: SessionDep,
    filters: Annotated[RegionFilter, Query()],
    moment: Moment,
    if_none_match: IfNoneMatch = None,
) -> Response:
    """Черги оператора, за якими область зараз має графік, від меншої до більшої.

    Використовуйте для вибору черги в застосунку: імена в `/v1/schedules` ті самі.

    Надішліть `ETag` назад у `If-None-Match`, щоб отримати порожню відповідь `304`, доки
    нічого не змінилося.
    """
    queues = await list_region_queues(session, filters.region, moment)
    return etag_response(to_json(queues), if_none_match)


@router.get(
    "/schedules/now",
    tags=["schedules"],
    summary="Чи є світло в черзі зараз",
    response_model=QueueOutlook,
    response_description="Стан черги зараз і найближчі зміни.",
    responses={**RESPONSES, **NOT_FOUND},
)
async def queue_now(
    session: SessionDep,
    filters: Annotated[QueueFilters, Query()],
    moment: Moment,
    if_none_match: IfNoneMatch = None,
) -> Response:
    """Чи є світло в черзі просто зараз, коли це зміниться і коли найближче відключення.

    Усе обчислено з графіка на сьогодні й завтра за київським часом. Слот із невідомим
    станом (наприклад, завтра, поки оператор не опублікував) дає `power: unknown`
    і не вважається зміною. Відповідь залежить від поточної хвилини, тож її можна
    кешувати лише ненадовго.

    `ETag` не залежить від поля `at`: `304` означає, що стан черги не змінився, і
    збережену відповідь можна показувати далі.
    """
    outlook = await get_queue_outlook(session, filters.region, filters.queue, moment)
    return etag_response(
        to_json(outlook),
        if_none_match,
        to_json(outlook.model_dump(exclude={"at"})),
    )
