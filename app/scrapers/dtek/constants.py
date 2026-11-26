from app.regions import Region
from app.schedules import PowerState
from app.scrapers.dtek.enums import HourState

SOURCE = "dtek"

URLS: dict[Region, str] = {
    Region.KYIV: "https://www.dtek-kem.com.ua/ua/shutdowns",
    Region.KYIV_OBLAST: "https://www.dtek-krem.com.ua/ua/shutdowns",
    Region.ODESA: "https://www.dtek-oem.com.ua/ua/shutdowns",
    Region.DNIPROPETROVSK: "https://www.dtek-dnem.com.ua/ua/shutdowns",
}

FACT_MARKER = "DisconSchedule.fact = "
HOURS = range(1, 25)

# `first`/`second`: живлення вимкнене лише в цій половині години.
# `maybe` — можливе відключення, яке ми не відрізняємо від відсутності даних; `mfirst` і
# `msecond` — можливе відключення лише в цій половині.
HOUR_SLOTS: dict[HourState, tuple[PowerState, PowerState]] = {
    HourState.YES: (PowerState.ON, PowerState.ON),
    HourState.NO: (PowerState.OFF, PowerState.OFF),
    HourState.FIRST: (PowerState.OFF, PowerState.ON),
    HourState.SECOND: (PowerState.ON, PowerState.OFF),
    HourState.MAYBE: (PowerState.UNKNOWN, PowerState.UNKNOWN),
    HourState.MAYBE_FIRST: (PowerState.UNKNOWN, PowerState.ON),
    HourState.MAYBE_SECOND: (PowerState.ON, PowerState.UNKNOWN),
}
