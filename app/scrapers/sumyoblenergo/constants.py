import re
from datetime import timedelta

from app.notices import NoticeKind

SOURCE = "sumyoblenergo"

# Власна стрічка новин сайту; її категорії відрізняють новини про відключення від решти.
URL = "https://www.soe.com.ua/api/news/preview/active?page=1&limit=10&order=desc"
OUTAGE_CATEGORIES = frozenset({"ГПВ", "Знеструмлення"})

# Допис лишається поточним оголошенням так довго: досить, щоб «графіки на 16-11»,
# опубліковані ввечері напередодні, охоплювали всю добу 16-го.
FRESH_FOR = timedelta(hours=36)
# Екстрені та аварійні графіки діють години, а не добу: старіший допис про них уже
# нічого не каже про зараз.
URGENT_FRESH_FOR = timedelta(hours=12)
URGENT_KINDS = frozenset({NoticeKind.EMERGENCY, NoticeKind.ACCIDENT})

# Заголовки пишуть дати як «16-11-2026»; парсер оголошень читає «16.11.2026».
DASH_DATE = re.compile(r"(\d{2})-(\d{2})-(\d{4})")
# Вставка тексту з розмітки через пробіл лишає його перед пунктуацією після <strong>.
SPACE_BEFORE_PUNCTUATION = re.compile(r"\s+([,.;:!?])")
