from collections.abc import Sequence
from datetime import date

from app.notices.constants import (
    CAUSE_LEAD,
    CAUSE_PATTERN,
    CLAUSE,
    KIND_PATTERNS,
    KIND_TEXTS,
    MAX_TEXT_LENGTH,
    SCHEDULE_NEGATION,
    SENTENCE_BREAK,
    SEVERITY,
)
from app.notices.enums import NoticeKind
from app.notices.schemas import Notice
from app.regions import Region
from app.utils.dates import find_day
from app.utils.text import clean


def classify_notice(text: str) -> list[NoticeKind]:
    """Види, на які вказує оголошення, найтерміновіші першими; `other`, якщо жодного."""
    lowered = text.lower()
    affirmed = " ".join(
        sentence
        for sentence in SENTENCE_BREAK.split(lowered)
        if not SCHEDULE_NEGATION.search(sentence)
    )
    found = {
        kind
        for pattern, kind in KIND_PATTERNS
        if pattern.search(affirmed if kind is NoticeKind.SCHEDULED else lowered)
    }
    return sorted(found, key=SEVERITY.__getitem__) or [NoticeKind.OTHER]


def cut_cause(sentence: str) -> str:
    """Речення до пояснення причини, яке починається зі вступного звороту чи з самого
    слова про причину й триває до кінця речення.
    """
    cause = CAUSE_PATTERN.search(sentence.lower())
    if not cause:
        return sentence
    leads = list(CAUSE_LEAD.finditer(sentence, 0, cause.start()))
    return sentence[: leads[-1].start() if leads else 0]


def scrub_cause(text: str, kinds: list[NoticeKind]) -> str:
    """Текст без пояснень причин: спершу вирізаються вставні частини між комами, потім
    кінець речення, що їх ще містить. Якщо нічого не лишилося, текст формулюється за
    видом.
    """
    text = CLAUSE.sub(
        lambda m: "" if CAUSE_PATTERN.search(m[0].lower()) else m[0], text
    )
    sentences = (cut_cause(sentence) for sentence in SENTENCE_BREAK.split(text))
    return clean(" ".join(sentences)) or KIND_TEXTS[kinds[0]]


def build_notice(region: Region, text: str, current: date) -> Notice | None:
    """Оголошення, яке знайшов провайдер, класифіковане; None, якщо текст порожній або
    говорить лише про причини, наслідки чи відновлення (див. `CAUSE_PATTERN`). Пояснення
    причин із тексту вилучаються.

    `current` — сьогодні, від якого відлічуються «16.11» без року, «сьогодні», «завтра».
    """
    text = clean(text)
    if not text:
        return None
    kinds = classify_notice(text)
    if kinds == [NoticeKind.OTHER] and CAUSE_PATTERN.search(text.lower()):
        return None
    return Notice(
        region=region,
        kinds=kinds,
        text=scrub_cause(text, kinds)[:MAX_TEXT_LENGTH],
        applies_on=find_day(text, current),
    )


def most_urgent(notices: Sequence[Notice]) -> Notice | None:
    """Найтерміновіше оголошення, за однакової терміновості — найперше в переліку."""
    return min(notices, key=lambda notice: SEVERITY[notice.kinds[0]], default=None)
