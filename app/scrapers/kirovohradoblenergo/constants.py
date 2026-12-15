import re

from app.schedules import PowerState
from app.scrapers.kirovohradoblenergo.enums import SlotValue

SOURCE = "kirovohradoblenergo"

PAGE_URL = "https://kiroe.com.ua/electricity-blackout"
PAGE_MARKER = "ajaxToken"
GRAPHS_URL = f"{PAGE_URL}/actual-gpv-graphs"

# Оголошення про режим на добу оператор публікує окремими дописами розділу
# «Попередження».
SITE_URL = "https://kiroe.com.ua"
WARNINGS_URL = f"{SITE_URL}/warning"
WARNINGS_MARKER = "blog_news_grid"
WARNING_MARKER = "kiroe_post-description"
WARNING_SELECTOR = ".kiroe_post-description"

# «warning/outage-forecast-november-17-2026»: адреса називає місяць англійською.
POST_LINK_PATTERN = re.compile(r"warning/outage-forecast-([a-z]+)-(\d{1,2})-(\d{4})")
MONTHS = {
    name: number
    for number, name in enumerate(
        (
            "january",
            "february",
            "march",
            "april",
            "may",
            "june",
            "july",
            "august",
            "september",
            "october",
            "november",
            "december",
        ),
        start=1,
    )
}

# Ендпоінт графіків відмовляє в запитах без токена, який вбудовує сторінка.
TOKEN_PATTERN = re.compile(r"ajaxToken['\"]?\s*:\s*['\"]([^'\"]+)")
AJAX_HEADERS = {"X-Requested-With": "XMLHttpRequest", "Referer": PAGE_URL}

# `10` — можливе відключення, що трактується як невідоме, як `maybe` у ДТЕК.
SLOT_STATES: dict[SlotValue, PowerState] = {
    SlotValue.ON: PowerState.ON,
    SlotValue.OFF: PowerState.OFF,
    SlotValue.POSSIBLE_OFF: PowerState.UNKNOWN,
}

SLOT_TIMES = [f"{hour:02d}:{minute:02d}" for hour in range(24) for minute in (0, 30)]
