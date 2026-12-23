from enum import IntEnum, StrEnum


class PowerState(IntEnum):
    """Живлення в мережі протягом одного 30-хвилинного слота; значення — символ
    слота."""

    UNKNOWN = 0
    ON = 1
    OFF = 2


class Power(StrEnum):
    """Чи є світло в черзі просто зараз."""

    ON = "on"
    OFF = "off"
    UNKNOWN = "unknown"


class Day(StrEnum):
    """Єдині доби, що повертаються; завтра — самі нулі, доки оператор не опублікує."""

    TODAY = "today"
    TOMORROW = "tomorrow"
