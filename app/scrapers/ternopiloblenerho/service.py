import logging

from app.scrapers import ScrapeClient, ScrapeError, parse_json
from app.scrapers.ternopiloblenerho.constants import API_URL, HEADERS, OPTION_KEYS
from app.scrapers.ternopiloblenerho.schemas import OPTION_ADAPTER

logger = logging.getLogger(__name__)


async def warn_if_published(http: ScrapeClient) -> None:
    """Пише WARNING, коли оператор нарешті завантажив картинку графіка: парсера для неї
    немає, бо зразка ще не було (див. TODO.md). Збій перевірки ніколи не заважає циклу.
    """
    for key in OPTION_KEYS:
        try:
            body = await http.get_json(f"{API_URL}?option_key={key}", headers=HEADERS)
            options = parse_json(OPTION_ADAPTER, body, "options")
        except ScrapeError as exc:
            logger.warning(
                "ternopiloblenerho/%s: check failed: %s: %s",
                key,
                type(exc).__name__,
                exc,
            )
            continue
        if any(option.value for option in options.members):
            logger.warning(
                "ternopiloblenerho/%s: option is no longer empty, save the file as a "
                "sample and write the parser",
                key,
            )
