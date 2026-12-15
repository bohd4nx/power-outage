import re

SOURCE = "kharkivoblenergo"

# Оператор переніс сайт на домен із `www`; голе `oblenergo.kharkiv.ua` у нього не
# налаштоване і відповідає 400.
URL = "https://www.oblenergo.kharkiv.ua"

# Оператор прибрав Drupal JSON:API (404), тож читаємо стрічку новин (сім дописів на
# сторінку) і сторінки дописів. Точного часу оновлення сайт не показує, лише дату.
NEWS_URL = f"{URL}/uk/media_centre/news"
NEWS_PAGES = 2
NEWS_MARKER = "views-field-field-datanews"
POST_MARKER = "field--name-body"

# «У Харківській області 16 листопада діятимуть графіки погодинних відключень» і
# «...15 листопада діятимуть погодинні відключення»: спільний корінь заголовків.
TITLE_ROOT = re.compile("відключен", re.IGNORECASE)
SCHEDULE_TITLE = re.compile(r"ГПВ|графік|погодинн", re.IGNORECASE)

# «УВАГА! НА ХАРКІВЩИНІ ЗАСТОСОВАНО ГРАФІКИ АВАРІЙНИХ ВІДКЛЮЧЕНЬ»: без доби в заголовку,
# діє, доки його не скасують, а скасування сайт не публікує, тож допис старший за добу
# вже нічого не каже. Пояснення «Чому застосовуються графіки аварійних...» не
# оголошення.
ALERT_TITLE = re.compile(r"аварійних\s+відключень", re.IGNORECASE)
NOT_AN_ALERT = re.compile(r"^чому|\?\s*$", re.IGNORECASE)
