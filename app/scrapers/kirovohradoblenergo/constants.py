import re

from app.schedules import PowerState
from app.scrapers.kirovohradoblenergo.enums import SlotValue

SOURCE = "kirovohradoblenergo"

PAGE_URL = "https://kiroe.com.ua/electricity-blackout"
PAGE_MARKER = "ajaxToken"
GRAPHS_URL = f"{PAGE_URL}/actual-gpv-graphs"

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
