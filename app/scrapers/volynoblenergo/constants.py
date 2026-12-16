SOURCE = "volynoblenergo"

API_URL = "https://api-voe-poweron.inneti.net"
GRAPHS_URL = f"{API_URL}/api/archive_gpv_graphs?order%5BdateGraph%5D=desc"
PNG_SIGNATURE = b"\x89PNG"

# Оператор публікує графік картинкою, і кожна нова версія доби — новий запис архіву.
# Сітка машинна: два кольори, фіксований макет. Дві таблиці по 12 черг (1.1, 1.2, ...,
# 6.2) і 24 півгодини: 00:00-12:00 та 12:00-24:00. Координати — центри клітинок.
IMAGE_SIZE = (1750, 2250)
FIRST_COLUMN_X = 205
COLUMN_STEP = 65
FIRST_ROW_Y = (448, 1339)
ROW_STEP = 60
COLUMNS = 24

LIGHT = (185, 200, 215)
DARK = (68, 110, 155)
# Найбільша відстань кольору клітинки від еталона: біла межа чи текст, що потрапили в
# точку, означають зсув макета.
COLOR_TOLERANCE = 40
