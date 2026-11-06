import json
import logging
import logging.config

from app.core.config import settings
from app.core.constants import LOGGING_CONFIG


def setup_logging() -> None:
    """Застосовує `logging.json` у воркері, де немає uvicorn; DEBUG за налаштуванням."""
    logging.config.dictConfig(json.loads(LOGGING_CONFIG.read_text()))
    if settings.DEBUG:
        logging.getLogger().setLevel(logging.DEBUG)
