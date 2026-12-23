class ScrapeError(Exception):
    """Основа для будь-якої невдачі отримати графік від джерела."""


class SourceUnavailableError(ScrapeError):
    """Мережевий збій або HTTP-помилка, що пережила всі повторні спроби."""


class SourceBlockedError(ScrapeError):
    """Сайт відповів, але далі повертав WAF-перевірку замість даних."""


class ParseError(ScrapeError):
    """Дані є, але не в очікуваній формі: імовірно, змінилася розмітка."""


class RetryError(Exception):
    """Внутрішній для клієнта: ця спроба невдала, спробувати знову після `delay`."""

    def __init__(self, failure: ScrapeError, delay: float | None = None) -> None:
        super().__init__(str(failure))
        self.failure = failure
        self.delay = delay
