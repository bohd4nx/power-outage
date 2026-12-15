SOURCE = "vinnytsiaoblenergo"

URL = "https://www.voe.com.ua/"
# Кожна сторінка сайту має банер стану мережі в шапці; у WAF-перевірки чи сторінки
# помилки шапки немає.
PAGE_MARKER = "voe-header"
# Без заголовку «Стан енергосистеми:», який сайт ховає.
NOTICE_SELECTOR = ".accident-info-block__container .popup-info"

# Банер показує лише те, що діє зараз і без дати; про завтра сайт повідомляє новинами
# «Введення ГПВ», «Запровадження ГОП», «Зміни по ГПВ» з датою в тексті. Тизер новини вже
# містить увесь її текст.
NEWS_URL = f"{URL}news"
NEWS_MARKER = "views-news__row"
NEWS_ROW_SELECTOR = ".views-news__row"
NEWS_TITLE_SELECTOR = ".content-teaser__title a"
NEWS_DATE_SELECTOR = ".date-format"
NEWS_BODY_SELECTOR = ".content-teaser__bottom"
# Сторінка новин кешується на три години, а Drupal ігнорує зайвий параметр: він і
# обходить кеш.
CACHE_BUSTER = "_"
