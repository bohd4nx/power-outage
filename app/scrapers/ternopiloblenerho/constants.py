API_URL = "https://api-poweron.toe.com.ua/api/options"
# Оператор не завантажував картинку графіка від 27.01.2026: обидва ключі порожні.
OPTION_KEYS = ("pw_gpv_image_today", "pw_gpv_image_tomorrow")
# На браузерний `Accept` API відповідає 500, а на `application/json` віддає простий
# масив без `hydra:member`.
HEADERS = {"Accept": "application/ld+json"}
