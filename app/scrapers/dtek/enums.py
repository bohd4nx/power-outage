from enum import StrEnum


class HourState(StrEnum):
    YES = "yes"
    NO = "no"
    FIRST = "first"
    SECOND = "second"
    MAYBE = "maybe"
    MAYBE_FIRST = "mfirst"
    MAYBE_SECOND = "msecond"
