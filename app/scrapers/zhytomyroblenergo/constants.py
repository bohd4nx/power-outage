import re

from app.schedules import PowerState

SOURCE = "zhytomyroblenergo"

URL = "https://www.ztoe.com.ua/unhooking-search.php"

# Є лише на справжній сторінці, тож за ним відрізняють WAF-перевірку.
PAGE_MARKER = "Дата оновлення інформації"

QUEUE_LABEL = re.compile(r"\d\.\d")
DATE_LABEL = re.compile(r"\d{2}\.\d{2}\.\d{4}")
UPDATED_PATTERN = re.compile(
    r"Дата оновлення інформації\s*-\s*(\d{2}:\d{2})\s+(\d{2}\.\d{2}\.\d{4})"
)
BACKGROUND_PATTERN = re.compile(r"background(?:-color)?:\s*([^;\"']+)")

# Сітка фарбує півгодини білим, коли світло є, і червоним, коли його немає.
STATE_BY_COLOR: dict[str, PowerState] = {
    "#ffffff": PowerState.ON,
    "#ff3333": PowerState.OFF,
}
