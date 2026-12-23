from enum import StrEnum


class SourceSort(StrEnum):
    """Порядок списку джерел.

    - `region`: за областю, далі за назвою джерела.
    - `source`: за назвою джерела, далі за областю.
    - `status`: найгірші першими (`stale`, `failing`, `ok`).
    - `last_success_at`: найдавніший успіх першим, джерела без успіху на початку.
    """

    REGION = "region"
    SOURCE = "source"
    STATUS = "status"
    LAST_SUCCESS_AT = "last_success_at"


class SourceHealth(StrEnum):
    """Стан джерела для області.

    - `ok`: остання перевірка вдалася.
    - `failing`: остання перевірка невдала, але успішна була не давніше за три цикли
      збору.
    - `stale`: успішної перевірки не було понад три цикли збору (за замовчуванням 90
      хвилин).
    """

    OK = "ok"
    FAILING = "failing"
    STALE = "stale"
