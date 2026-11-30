import re

from app.schedules import PowerState
from app.scrapers.chernivtsioblenergo.enums import SlotMark

SOURCE = "chernivtsioblenergo"

URL = "https://oblenergo.cv.ua/shutdowns/"
NEXT_URL = f"{URL}?next"

# Лише справжня сторінка має сітку; WAF-перевірка чи сторінка помилки — ні.
GRID_MARKER = 'id="gsv"'

GRID_SELECTOR = "#gsv"
DATE_SELECTOR = "#gsv ul p"
GROUP_ROW_PATTERN = re.compile(r"inf(\d+)")
UPDATED_SELECTOR = "#gsv_a b"

UPDATED_FORMAT = "%H:%M"

# «Можливо заживлені»: живлення може бути, а може не бути, що трактується як невідоме.
STATES: dict[SlotMark, PowerState] = {
    SlotMark.POWERED: PowerState.ON,
    SlotMark.OFF: PowerState.OFF,
    SlotMark.MAYBE_POWERED: PowerState.UNKNOWN,
}
