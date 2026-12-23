import hashlib
from typing import Annotated

from fastapi import Header, Response

# Коротке вікно: nginx кешує успішні відповіді на ті самі 30 с, а `ETag` дає дешевий
# `304`, тож довше тримати немає потреби.
CACHE_CONTROL = "public, max-age=30"

IfNoneMatch = Annotated[
    str | None,
    Header(
        description="ETag попередньої відповіді; якщо він збігається з поточним, "
        "повертається порожня відповідь `304`"
    ),
]


def make_etag(*parts: str) -> str:
    """Сильний валідатор для всього, що визначає тіло відповіді."""
    digest = hashlib.blake2b("|".join(parts).encode(), digest_size=16).hexdigest()
    return f'"{digest}"'


def etag_matches(header: str | None, etag: str) -> bool:
    """Чи `If-None-Match` називає цей ETag: враховує `*`, слабкі форми `W/` та списки
    через кому, які надсилають клієнти.
    """
    if not header:
        return False
    if header.strip() == "*":
        return True
    return etag in {tag.strip().removeprefix("W/") for tag in header.split(",")}


def not_modified(etag: str) -> Response:
    return Response(
        status_code=304, headers={"ETag": etag, "Cache-Control": CACHE_CONTROL}
    )


def cacheable_json(body: bytes, etag: str) -> Response:
    return Response(
        content=body,
        media_type="application/json",
        headers={"ETag": etag, "Cache-Control": CACHE_CONTROL},
    )


def etag_response(
    body: bytes, if_none_match: str | None, state: bytes | None = None
) -> Response:
    """JSON-відповідь, чий ETag рахується від тіла (або від `state`, якщо в тілі є
    поля, що міняються самі собою, як момент запиту); `304`, коли клієнт його вже має.
    """
    etag = make_etag((state or body).decode())
    if etag_matches(if_none_match, etag):
        return not_modified(etag)
    return cacheable_json(body, etag)
