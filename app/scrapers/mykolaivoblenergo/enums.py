from enum import StrEnum


class SlotType(StrEnum):
    """Що таблиця оператора показує в одній клітинці черга/слот (відсутній запис
    означає, що світло є).

    - `off`: планове відключення.
    - `sure_off`: відключення, що діє зараз.
    - `probably_off`: перехід, коли світло вмикають або вимикають.
    - `possible_outage`: відключення, яке може статися.
    """

    OFF = "OFF"
    SURE_OFF = "SURE_OFF"
    PROBABLY_OFF = "PROBABLY_OFF"
    POSSIBLE_OUTAGE = "POSSIBLE_OUTAGE"
