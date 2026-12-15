from app.regions import Region
from app.schedules import PowerState
from app.scrapers.yasno.enums import SlotType

BASE_URL = "https://app.yasno.ua/api/blackout-service/public/shutdowns/regions"

# Власні id Yasno: область 25 — Київ (оператор 902, ДТЕК Київські електромережі),
# область 3 — Дніпро, де працюють два оператори зі своїми графіками: ДнЕМ (301) і ЦЕК
# (303). Кожен оператор — окреме джерело, бо область має один рядок на джерело.
OPERATORS: dict[str, dict[Region, str]] = {
    "yasno": {Region.KYIV: "25/dsos/902"},
    "yasno-dnem": {Region.DNIPROPETROVSK: "3/dsos/301"},
    "yasno-cek": {Region.DNIPROPETROVSK: "3/dsos/303"},
}

# Читається лише доба з опублікованим графіком; для ще не опублікованої доби Yasno
# відповідає «WaitingForSchedule» без слотів.
SCHEDULE_STATUS = "ScheduleApplies"
EMERGENCY_STATUS = "EmergencyShutdowns"

# Yasno позначає добу як екстрену без власного тексту; формулювання проходить через
# `build_notice`, як і будь-яке інше оголошення.
EMERGENCY_TEXT = "Діють екстрені відключення {days}."

SLOT_STATES: dict[SlotType, PowerState] = {
    SlotType.NOT_PLANNED: PowerState.ON,
    SlotType.DEFINITE: PowerState.OFF,
    # Можливе відключення, як `maybe` у ДТЕК: невідомо.
    SlotType.POSSIBLE: PowerState.UNKNOWN,
    SlotType.UNKNOWN: PowerState.UNKNOWN,
}
