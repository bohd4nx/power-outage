from pathlib import Path

# Сайти часто відповідають перехідним 403/429/5xx на сплеск запитів чи клієнта, схожого
# на бота.
RETRY_STATUSES = frozenset({403, 408, 429, 500, 502, 503, 504})
BLOCKED_STATUSES = frozenset({403})

TIMEOUT = 20

# Запитів до одного сайту одночасно: області та сторінки одного оператора йдуть
# паралельно, але сайти обмежують частоту за IP.
PER_HOST_REQUESTS = 2
ATTEMPTS = 4
# Усі спроби одного запиту разом: інакше 4 спроби по `TIMEOUT` і відступи (до 170 с)
# перевищили б `REGION_TIMEOUT` раннера, де запити областей із дописами йдуть двома
# ланками поспіль, а помилка загубила б причину.
REQUEST_BUDGET = 50
BACKOFF_BASE = 1.0
BACKOFF_MAX = 30.0

# Проміжні сертифікати, яких не віддають самі сервери (chernihivoblenergo.com.ua); їхні
# корені вже є в certifi.
INTERMEDIATES = (Path(__file__).with_name("sectigo_dv_r36.pem"),)
