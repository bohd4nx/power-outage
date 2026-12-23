import re

SOURCE = "rivneoblenergo"

URL = "https://www.roe.vsei.ua/disconnections"

# Таблиця графіка: заголовок називає підчерги, кожен наступний рядок — дата.
TABLE_MARKER = "Підчерга"
DATE_CELL = re.compile(r"\d{2}\.\d{2}\.\d{4}")

PENDING = "Очікується"
