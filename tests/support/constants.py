from datetime import date, datetime

from app.utils.dates import TIMEZONE, now

NOW = datetime(2026, 11, 16, 3, 0, tzinfo=TIMEZONE)
TODAY = date(2026, 11, 16)
TOMORROW = date(2026, 11, 17)

# Один момент на весь прогон: тести баз і API рахують від нього, а не від годинника, тож
# перетин київської півночі посеред прогону нічого не ламає.
MOMENT = now()
DAY = MOMENT.date()
