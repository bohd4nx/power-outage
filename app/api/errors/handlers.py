import logging
from socket import gaierror
from typing import cast

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

from app.api.exceptions import (
    ApiError,
    InternalServerError,
    NotFoundError,
    ServiceUnavailableError,
)
from app.schedules import ScheduleNotFoundError

logger = logging.getLogger(__name__)


def error_response(error: ApiError) -> JSONResponse:
    return JSONResponse(
        status_code=error.status_code,
        content={"detail": error.detail},
        headers=error.headers,
    )


async def api_error_handler(_: Request, exc: Exception) -> JSONResponse:
    # Starlette вибирає обробник за типом винятку, але типізує його як Exception.
    return error_response(cast(ApiError, exc))


async def schedule_not_found_handler(_: Request, exc: Exception) -> JSONResponse:
    return error_response(NotFoundError(str(exc)))


async def database_error_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.error(
        "database failure on %s %s: %s",
        request.method,
        request.url.path,
        type(exc).__name__,
        exc_info=exc,
    )
    return error_response(ServiceUnavailableError())


async def unhandled_error_handler(_: Request, __: Exception) -> JSONResponse:
    # Starlette після цього піднімає виняток повторно, тож трасування логує сам
    # сервер.
    return error_response(InternalServerError())


def register_exception_handlers(app: FastAPI) -> None:
    """`ApiError` — зі своїм статусом, збої БД чи мережі — 503, решта — 500."""
    app.add_exception_handler(ApiError, api_error_handler)
    app.add_exception_handler(ScheduleNotFoundError, schedule_not_found_handler)
    # Помилки самого коду (`InvalidRequestError` від lazy="raise" тощо) сюди не входять:
    # це 500. Інші OSError (відсутній файл, права доступу) теж помилки коду.
    for error in (
        DBAPIError,
        PoolTimeoutError,
        ConnectionError,
        TimeoutError,
        gaierror,
    ):
        app.add_exception_handler(error, database_error_handler)
    app.add_exception_handler(Exception, unhandled_error_handler)
