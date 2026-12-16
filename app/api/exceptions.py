# Через стільки секунд клієнту варто повторити запит, коли база недоступна.
RETRY_AFTER_SECONDS = 5


class ApiError(Exception):
    """Помилка, яку API повертає клієнту: статус, текст у `detail` і, за потреби,
    заголовки. Підкласи задають значення за замовчуванням.
    """

    status_code = 400
    detail = "Request is invalid"

    def __init__(
        self, detail: str | None = None, headers: dict[str, str] | None = None
    ) -> None:
        self.detail = detail or self.detail
        self.headers = headers
        super().__init__(self.detail)


class NotFoundError(ApiError):
    status_code = 404
    detail = "Requested resource was not found"


class ServiceUnavailableError(ApiError):
    status_code = 503
    detail = "Service temporarily unavailable"

    def __init__(
        self, detail: str | None = None, retry_after: int = RETRY_AFTER_SECONDS
    ) -> None:
        super().__init__(detail, {"Retry-After": str(retry_after)})


class InternalServerError(ApiError):
    status_code = 500
    detail = "Internal server error"
