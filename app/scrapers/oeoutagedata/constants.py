from app.regions import Region

SOURCE = "oeoutagedata"

# Громадське дзеркало (github.com/yaroslav2901/OE_OUTAGE_DATA), що перепублікує графіки
# операторів, чиїх сайтів ми не можемо прочитати. Говорить у форматі ДТЕК.
BASE_URL = "https://raw.githubusercontent.com/yaroslav2901/OE_OUTAGE_DATA/main/data"

# Області без прямого провайдера та Харківщина: тут дзеркало лише запасне, поки сайт
# оператора лежить (порядок задає `SOURCE_PRIORITY`). Для Тернополя див. `MIRRORS`.
FILES: dict[Region, str] = {
    Region.CHERNIHIV: "Chernihivoblenergo.json",
    Region.KHARKIV: "Kharkivoblenerho.json",
    Region.ZAKARPATTIA: "Zakarpattiaoblenerho.json",
}

# Графік Тернопільщини оператор не віддає (`api-poweron.toe.com.ua` приймає лише
# адресу), тож він із цього ж дзеркала, але під власним джерелом: область має прямий
# провайдер, а не спільний.
MIRRORS: dict[str, dict[Region, str]] = {
    SOURCE: FILES,
    "ternopiloblenerho": {Region.TERNOPIL: "Ternopiloblenerho.json"},
}
