from typing import Any

from app.api.errors.schemas import ErrorResponse

RESPONSES: dict[int | str, dict[str, Any]] = {
    304: {"description": "`If-None-Match` збігся з поточним ETag; тіла немає."},
    503: {
        "model": ErrorResponse,
        "description": "База даних недоступна; повторіть запит через `Retry-After`.",
        "headers": {
            "Retry-After": {
                "description": "Скільки секунд зачекати перед повтором.",
                "schema": {"type": "integer"},
            }
        },
    },
}

NOT_FOUND: dict[int | str, dict[str, Any]] = {
    404: {
        "model": ErrorResponse,
        "description": "Для запитаної області, доби чи черги немає графіка; `detail` "
        "каже, чого саме.",
    }
}
