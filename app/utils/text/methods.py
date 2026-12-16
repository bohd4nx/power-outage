import hashlib

from selectolax.lexbor import LexborHTMLParser, LexborNode

# Порядок кодових точок не збігається з алфавітом: «і», «ї», «є», «ґ» опиняються після
# «я»; тому сортуємо за цим алфавітом.
ALPHABET = "абвгґдеєжзиіїйклмнопрстуфхцчшщьюя"


def clean(text: str) -> str:
    return " ".join(text.split())


def text_of(node: LexborNode) -> str:
    """Текст елемента однією лінією: теги-сусіди розділені пробілом, а не склеєні."""
    return clean(node.text(separator=" "))


def ukrainian_sort_key(text: str) -> tuple[int, ...]:
    """Ключ порядку за українським алфавітом; решта символів (пробіл, дефіс) іде перед
    літерами.
    """
    return tuple(ALPHABET.find(letter) for letter in text.lower())


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def html_text(html: str) -> str:
    return clean(LexborHTMLParser(html).text(separator=" "))
