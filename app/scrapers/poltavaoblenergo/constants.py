import re

from app.schedules import PowerState

SOURCE = "poltavaoblenergo"

# Сторінка самого оператора запитує в цього ендпоінта добу, передаючи поле форми
# seldate={"date_in": "16-11-2026"}. Він відповідає HTML-блоком з інформацією
# оператора і діаграмою черг або нічим для доби, яку ще не опубліковано.
URL = "https://www.poe.pl.ua/customs/newgpv-info.php"
DATE_FORMAT = "%d-%m-%Y"

INFO_SELECTOR = "div.gpvinfodetail"
# Інформаційний блок закінчується там, де починається порядок черг.
INFO_END = "Порядок відключення черг"
TABLE_SELECTOR = "table.gpv-table"
QUEUE_SELECTOR = "td.gpv-q"
CELL_SELECTOR = "td.gpv-c"

# Жовта клітинка — «час, потрібний на перемикання, живлення може бути вимкнене»:
# невідомо.
CELL_STATES = {
    "gpv-s1": PowerState.ON,
    "gpv-s2": PowerState.OFF,
    "gpv-s3": PowerState.UNKNOWN,
}

# «Оновлено: 15 листопада 2026 22:46» наприкінці відповіді.
UPDATED_PATTERN = re.compile(
    r"Оновлено:\s*(\d{1,2})\s+([а-яіїєґ]+)\s+(\d{4})\s+(\d{1,2}):(\d{2})", re.IGNORECASE
)
