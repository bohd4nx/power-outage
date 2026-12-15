import re

SOURCE = "cherkasyoblenergo"

# Сайт — Nuxt-застосунок над власним JSON API: список новин і окремий запит на допис.
API_URL = "https://www.cherkasyoblenergo.com/api/v1/posts"
# Графік, ГОП і оновлення разом з іншими новинами дають на добу до десятка дописів,
# тож двадцяти вистачає на кілька діб.
LIST_URL = f"{API_URL}?lang=uk&page=0&size=20"
POST_QUERY = "lang=uk"

# «hrafik-pohodynnykh-vidklyuchen-hpv-na-16-lystopada» і дописи «onovleno-», що його
# замінюють: на одну добу може бути декілька дописів.
POST_SLUG_PATTERN = re.compile(
    r"(?:onovleno-)?hrafik-pohodynnykh-vidklyuchen-hpv-na-(\d{1,2})-"
)

# Дописи без доби в заголовку: «застосовані графіки аварійних відключень (ГАВ)»
# і «для промисловості ... діятимуть графіки обмеження потужності (ГОП)». ГОП указує
# день у тексті, ГАВ діє, доки його не скасують, а скасування сайт не публікує, тож
# допис старший за добу вже нічого не каже.
ALERT_TITLE = re.compile(r"\(ГАВ\)|\(ГОП\)|аварійних відключень|обмеження потужності")
