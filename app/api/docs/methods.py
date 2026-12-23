from typing import Any

from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi
from fastapi.responses import HTMLResponse
from scalar_fastapi import AgentScalarConfig, Layout, Theme, get_scalar_api_reference

from app.api.docs.constants import DESCRIPTION, ETAG_RESPONSE_HEADERS
from app.sources import stale_after


def description() -> str:
    """Опис API з порогом `stale` у хвилинах."""
    minutes = int(stale_after().total_seconds() // 60)
    return DESCRIPTION.replace("{stale_minutes}", str(minutes))


def scalar_page(openapi_url: str | None, title: str) -> HTMLResponse:
    return get_scalar_api_reference(
        openapi_url=openapi_url,
        title=title,
        layout=Layout.MODERN,
        theme=Theme.DEFAULT,
        show_developer_tools="localhost",
        telemetry=False,
        default_open_all_tags=True,
        expand_all_responses=True,
        agent=AgentScalarConfig(disabled=True),
        hide_client_button=True,
        overrides={"operationTitleSource": "summary"},
    )


def build_openapi(app: FastAPI) -> dict[str, Any]:
    """Схема FastAPI з `ETag` і `Cache-Control` у відповідях `/v1/...`, які додає код
    ендпоінтів, а не декоратори.
    """
    if app.openapi_schema:
        return app.openapi_schema

    schema = get_openapi(
        title=app.title,
        version=app.version,
        description=app.description,
        tags=app.openapi_tags,
        servers=app.servers,
        routes=app.routes,
    )
    for path, item in schema["paths"].items():
        ok = item.get("get", {}).get("responses", {}).get("200")
        if ok and path.startswith("/v1/"):
            ok.setdefault("headers", {}).update(ETAG_RESPONSE_HEADERS)
    app.openapi_schema = schema
    return schema
