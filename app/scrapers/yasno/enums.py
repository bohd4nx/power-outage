from enum import StrEnum


class SlotType(StrEnum):
    NOT_PLANNED = "NotPlanned"
    DEFINITE = "Definite"
    POSSIBLE = "Possible"
    UNKNOWN = "Unknown"
