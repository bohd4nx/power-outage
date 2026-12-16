import re

SOURCE = "khmelnytskoblenergo"

URL = "https://www.hoe.com.ua"

# «/post/prognoz-gpv-na-16-listopada.html»: допис на добу, названий за днем і місяцем.
# Оператор називає їх по-різному («pogodinni-vidkljuchennja-na-15-listopada»,
# «prognoz-obmezhen-na-12-listopada»), тож шукається кожен із цих зачинів.
POST_LINK_PATTERN = re.compile(
    r'href="(/post/(?:prognoz-gpv|pogodinni-vidkljuchennja|prognoz-obmezhen)'
    r'-na-(\d{1,2})-[a-z]+\.html)"'
)

INDEX_MARKER = "/post/"
POST_SELECTOR = "div.post"
POST_MARKER = 'class="post"'

# Кожна версія графіка в дописі починається цим реченням.
VERSION_START = re.compile(r"За розпорядженням")

# «ОНОВЛЕНО, 23:00» у заголовку, «оновлено о 23:00, 15.11.2026» чи «оновлено з 15:00,
# 16.11.2026» у тексті, «(16:00)» і «(з 17:30)» у вступі старіших версій. Без дати —
# лише час доби.
UPDATED_PATTERN = re.compile(
    r"(?:оновлено,?\s*(?:[оз]\s+)?|\((?:з\s+)?(?=\d{1,2}:\d{2}\)))"
    r"(\d{1,2}):(\d{2})(?:,\s*(\d{2}\.\d{2}\.\d{4}))?",
    re.IGNORECASE,
)
