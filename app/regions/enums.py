from enum import StrEnum


class Region(StrEnum):
    """Slug областей, міста Києва та АР Крим у національній транслітерації."""

    CRIMEA = "avtonomna-respublika-krym"
    VINNYTSIA = "vinnytska-oblast"
    VOLYN = "volynska-oblast"
    DNIPROPETROVSK = "dnipropetrovska-oblast"
    DONETSK = "donetska-oblast"
    ZHYTOMYR = "zhytomyrska-oblast"
    ZAKARPATTIA = "zakarpatska-oblast"
    ZAPORIZHZHIA = "zaporizka-oblast"
    IVANO_FRANKIVSK = "ivano-frankivska-oblast"
    KYIV_OBLAST = "kyivska-oblast"
    KIROVOHRAD = "kirovohradska-oblast"
    LUHANSK = "luhanska-oblast"
    LVIV = "lvivska-oblast"
    MYKOLAIV = "mykolaivska-oblast"
    ODESA = "odeska-oblast"
    POLTAVA = "poltavska-oblast"
    RIVNE = "rivnenska-oblast"
    SUMY = "sumska-oblast"
    TERNOPIL = "ternopilska-oblast"
    KHARKIV = "kharkivska-oblast"
    KHERSON = "khersonska-oblast"
    KHMELNYTSKYI = "khmelnytska-oblast"
    CHERKASY = "cherkaska-oblast"
    CHERNIVTSI = "chernivetska-oblast"
    CHERNIHIV = "chernihivska-oblast"
    KYIV = "kyiv"


class RegionSort(StrEnum):
    """Порядок списку областей.

    - `status`: спершу області з графіком (свіжі перед застарілими), далі за назвою.
    - `name`: за назвою в українському алфавіті.
    - `region`: за slug.
    - `updated_at`: найновіше оновлений графік першим, області без графіка в кінці.
    """

    STATUS = "status"
    NAME = "name"
    REGION = "region"
    UPDATED_AT = "updated_at"


class Freshness(StrEnum):
    """Наскільки актуальний графік області на момент запиту.

    - `fresh`: остання успішна перевірка джерела була не давніше за три цикли збору.
    - `stale`: останній відомий графік, успішної перевірки не було понад три цикли
      збору.
    - `no_data`: графіка немає взагалі.
    """

    NO_DATA = "no_data"
    FRESH = "fresh"
    STALE = "stale"
