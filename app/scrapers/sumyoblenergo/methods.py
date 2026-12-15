from datetime import datetime

from app.notices import Notice, NoticeKind, build_notice, most_urgent
from app.regions import Region
from app.scrapers import CANCELLED, parse_json
from app.scrapers.sumyoblenergo.constants import (
    DASH_DATE,
    FRESH_FOR,
    OUTAGE_CATEGORIES,
    SPACE_BEFORE_PUNCTUATION,
    URGENT_FRESH_FOR,
    URGENT_KINDS,
)
from app.scrapers.sumyoblenergo.schemas import NEWS_ADAPTER
from app.utils.dates import kyiv_date
from app.utils.text import html_text


def extract_notice(text: str, region: Region, current: datetime) -> Notice | None:
    """Найтерміновіше оголошення з новин за останню добу з половиною, що оголошують
    режим відключень, а не найновіше: графік на завтра не затуляє ГАВ, що діє зараз.
    Екстрені й аварійні лишаються недовго, а скасовані не лишаються зовсім; None, якщо
    нічого такого немає або воно вже говорить про минулу добу.

    Новини про відновлення чи наслідки не оголошення й не затуляють справжнє.
    """
    items = parse_json(NEWS_ADAPTER, text, "Sumy news").items
    recent = sorted(
        (
            item
            for item in items
            if item.created_at >= current - FRESH_FOR
            and any(category.name in OUTAGE_CATEGORIES for category in item.categories)
        ),
        key=lambda item: item.created_at,
        reverse=True,
    )
    notices = []
    for item in recent:
        body = html_text(item.content)
        text = SPACE_BEFORE_PUNCTUATION.sub(
            r"\1", DASH_DATE.sub(r"\1.\2.\3", f"{item.title}. {body}")
        )
        # «Сьогодні»/«завтра» рахуються від дня публікації новини, а не від читання.
        notice = build_notice(region, text, kyiv_date(item.created_at))
        if (
            notice
            and notice.kinds != [NoticeKind.OTHER]
            and not (notice.applies_on and notice.applies_on < current.date())
            and not CANCELLED.search(text)
            and not (
                notice.kinds[0] in URGENT_KINDS
                and item.created_at < current - URGENT_FRESH_FOR
            )
        ):
            notices.append(notice)
    return most_urgent(notices)
