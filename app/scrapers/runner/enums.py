from enum import StrEnum


class Outcome(StrEnum):
    """До чого дійшов збір однієї області. `empty`: джерело відповіло, але не публікує
    графіка, — це успішна перевірка.
    """

    STORED = "stored"
    UNCHANGED = "unchanged"
    EMPTY = "empty"
    FAILED = "failed"
