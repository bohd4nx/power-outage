import re

from app.regions import Region

# «10:00-14:00», як пишуть сайти, із зайвими пробілами та різновидами тире.
INTERVAL = r"(\d{1,2})\s*:\s*(\d{2})\s*[-–—]\s*(\d{1,2})\s*:\s*(\d{2})"
INTERVAL_PATTERN = re.compile(INTERVAL)

# Черга та низка проміжків одразу за нею, «1.1 – 10:00-14:00; 20:00-24:00.». Читається
# лише ця низка, тож час деінде на сторінці (контакти) не потрапляє.
QUEUE_INTERVALS_PATTERN = re.compile(
    rf"(?<![\d:.])([1-9]\.[1-9])(?![\d.]|:\d)\s*[-–—:]?\s*((?:{INTERVAL}[\s;,.]*)+)"
)

DATE_FORMAT = "%d.%m.%Y"
DATE_TIME_FORMAT = "%d.%m.%Y %H:%M"
TIME_DATE_FORMAT = "%H:%M %d.%m.%Y"

# Без цього заголовка деякі API (Львівобленерго) відповідають 500 на браузерний
# `Accept: text/html`.
JSON_HEADERS = {"Accept": "application/json"}

# Області, які ми не читаємо: для Донеччини, Луганщини, Херсонщини та Криму джерел
# немає й не буде, Суми й Вінниця віддають черги лише за адресою або за захистом від
# автоматичного читання (див. `TODO.md`).
UNSCRAPED = frozenset(
    {
        Region.CRIMEA,
        Region.DONETSK,
        Region.KHERSON,
        Region.LUHANSK,
        Region.SUMY,
        Region.VINNYTSIA,
    }
)
