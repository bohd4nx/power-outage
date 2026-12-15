SOURCE = "ivanofrankivskoblenergo"

# Відповідь на чергу — це доби, для яких оператор її опублікував; порожній список
# означає, що графіка немає. Перелік черг (`/gpv-queue-list`) незмінний, тому зашитий.
QUEUE_URL = "https://be-svitlo.oe.if.ua/schedule-by-queue?queue={queue}"

# Стрічка статей змішана (навчання, тарифи), розділу про режим немає: режим
# розпізнається за заголовком, бо текст пояснень теж називає аварійні відключення.
ARTICLES_URL = "https://oe.if.ua/uk/articles"
ARTICLES_MARKER = "infocentr-item"
ARTICLE_SELECTOR = "li.infocentr-item"
ARTICLE_TITLE_SELECTOR = "h6"
ARTICLE_DATE_SELECTOR = ".date"

OUTAGE_STATUS = 1
