from app.schedules import PowerState
from app.scrapers.mykolaivoblenergo.enums import SlotType

SOURCE = "mykolaivoblenergo"

BASE_URL = "https://off.energy.mk.ua"
QUEUES_URL = f"{BASE_URL}/api/outage-queue/by-type/3"
SLOTS_URL = f"{BASE_URL}/api/schedule/time-series"
SCHEDULES_URL = f"{BASE_URL}/api/v2/schedule/active"

# Цей запит оператор будує від 20 до 90+ секунд, а іноді не відповідає зовсім; дві
# спроби по 45 с ловлять зависання краще за одну довгу. Бюджет лишається в межах
# `REGION_TIMEOUT`.
SCHEDULES_TIMEOUT = 45
SCHEDULES_BUDGET = 100

# В оператора три види черг; підчерги («1.1», «1.2», ...) — ті, які показує таблиця
# графіка і які відповідають нашому формату черг.
# `probably_off` і `possible_outage` не гарантують відключення: як `maybe` у ДТЕК, вони
# трактуються як невідоме.
SLOT_STATES: dict[SlotType, PowerState] = {
    SlotType.OFF: PowerState.OFF,
    SlotType.SURE_OFF: PowerState.OFF,
    SlotType.PROBABLY_OFF: PowerState.UNKNOWN,
    SlotType.POSSIBLE_OUTAGE: PowerState.UNKNOWN,
}

# Коли два записи претендують на один слот, перемагає певніше відключення.
PRECEDENCE = {PowerState.ON: 0, PowerState.UNKNOWN: 1, PowerState.OFF: 2}
