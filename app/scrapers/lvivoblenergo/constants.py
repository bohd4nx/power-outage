import re

SOURCE = "lvivoblenergo"

# Елементи меню «Today» і «Tomorrow» сайту оператора; весь розділ (`/api/menus`) важить
# понад 2 МБ, бо містить увесь архів, а перелік без `/{id}` ігнорує фільтри й віддає
# майже 100 МБ.
BASE_URL = "https://api.loe.lviv.ua/api/menu_items"
TODAY_URL = f"{BASE_URL}/238"
TOMORROW_URL = f"{BASE_URL}/256"

# Новини сайту змішані (вакансії, лічильники), розділу про режим немає. Без
# `itemsPerPage` перелік важить понад 300 КБ.
NEWS_URL = "https://api.loe.lviv.ua/api/news?itemsPerPage=10"

DAY_PATTERN = re.compile(r"Графік погодинних відключень на (\d{2}\.\d{2}\.\d{4})")
STAMP_PATTERN = re.compile(r"Інформація станом на (\d{2}:\d{2} \d{2}\.\d{2}\.\d{4})")
GROUP_PATTERN = re.compile(r"Група (\d\.\d)\.\s*(.*)")
OUTAGE_PATTERN = re.compile(r"з (\d{2}:\d{2}) до (\d{2}:\d{2})")
POWER_ON_TEXT = "Електроенергія є"
