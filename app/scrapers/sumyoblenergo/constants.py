import re
from pathlib import Path

SOURCE = "sumyoblenergo"

BASE_URL = "https://www.soe.com.ua"
# JSON API оператора відкрите лише його сайту, а `robots.txt` забороняє `/api/`: читаємо
# тільки сторінки новин. Дві, бо графік доби можуть витіснити з першої інші новини.
NEWS_URLS = (
    f"{BASE_URL}/press-service/news",
    f"{BASE_URL}/press-service/news?page=2",
)
NEWS_MARKER = "newsItems"
CATEGORY = "ГПВ"

# Дані Next.js, розбиті на шматки по всій сторінці.
FLIGHT_PATTERN = re.compile(r"self\.__next_f\.push\((\[.*?\])\)</script>", re.DOTALL)
IMAGE_PATTERN = re.compile(r"/uploads/public/news/[0-9a-f]{32}\.png")
PNG_SIGNATURE = b"\x89PNG"

# Таблиця машинна: заголовок і 12 рядків черг 1.1, 1.2, ..., 6.2, у кожному по комірці
# «08:00 - 12:00» на відключення. Ширина росте разом із найдовшим рядком.
BASE_WIDTH = 780
HEIGHT = 1862
ROW_TOPS = (240, 370, 500, 631, 761, 891, 1022, 1152, 1282, 1413, 1543, 1673)
FIRST_BOX_X = 202
BOX_STEP = 272
# Сіра комірка в чергах x.1, жовта в x.2.
BOX_COLORS = ((241, 241, 241), (255, 249, 205))

# Рядок із часом усередині комірки: (ліво, верх, право, низ) від її кута.
TIME_LINE = (6, 14, 233, 58)
# Темніше за це — чорнило; світліше за `PAPER_LEVEL` — тло комірки.
INK_LEVEL = 128
PAPER_LEVEL = 225
# «HH:MM - HH:MM»: 11 знаків, серед них цифри на цих місцях.
GLYPHS_PER_LINE = 11
DIGIT_PLACES = (0, 1, 3, 4, 6, 7, 9, 10)

# Десять цифр 0-9 поспіль, вирізаних зі справжніх таблиць.
TEMPLATES_PATH = Path(__file__).with_name("digits.png")
GLYPH_SIZE = (17, 23)
# Середня різниця яскравості: та сама цифра дає до 15, інша щонайменше на 34 більше.
MAX_DIFFERENCE = 25
MIN_MARGIN = 15
