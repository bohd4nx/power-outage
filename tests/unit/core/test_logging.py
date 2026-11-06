import logging
import re
from collections.abc import Iterator
from pathlib import Path

import pytest

from app.core import settings, setup_logging

LOGGERS = (
    "",
    "uvicorn",
    "uvicorn.error",
    "uvicorn.access",
    "sqlalchemy.engine",
    "asyncio",
)


@pytest.fixture(autouse=True)
def restore_logging() -> Iterator[None]:
    """dictConfig переналаштовує глобальні логери; після тесту повертаємо як було."""
    saved = {
        name: (
            logging.getLogger(name).handlers[:],
            logging.getLogger(name).level,
            logging.getLogger(name).propagate,
        )
        for name in LOGGERS
    }
    yield
    for name, (handlers, level, propagate) in saved.items():
        logger = logging.getLogger(name)
        logger.handlers[:] = handlers
        logger.setLevel(level)
        logger.propagate = propagate


def test_the_root_logger_writes_one_line_format_at_info() -> None:
    setup_logging()
    root = logging.getLogger()
    record = logging.LogRecord("app.x", logging.INFO, "f.py", 1, "hello", None, None)

    line = root.handlers[0].format(record)

    assert root.level == logging.INFO
    assert re.fullmatch(
        r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d{3} INFO     app\.x: hello", line
    )


def test_access_log_has_its_own_handler_and_does_not_double_up() -> None:
    setup_logging()

    access = logging.getLogger("uvicorn.access")

    assert (len(access.handlers), access.propagate) == (1, False)


def test_noisy_libraries_are_kept_to_warnings() -> None:
    setup_logging()

    assert logging.getLogger("sqlalchemy.engine").level == logging.WARNING
    assert logging.getLogger("asyncio").level == logging.WARNING


def test_debug_setting_lowers_the_root_level(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "DEBUG", True)

    setup_logging()

    assert logging.getLogger().level == logging.DEBUG


def test_the_config_is_found_from_any_working_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    setup_logging()

    assert logging.getLogger().level == logging.INFO
