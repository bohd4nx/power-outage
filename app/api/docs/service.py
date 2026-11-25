from functools import partial

from fastapi import FastAPI
from fastapi.responses import HTMLResponse

from app.api.docs.methods import build_openapi, scalar_page


def register_docs(app: FastAPI) -> None:
    """Підміняє схему OpenAPI та віддає документацію на `/docs`."""
    app.openapi = partial(build_openapi, app)  # type: ignore[method-assign]

    @app.get("/docs", include_in_schema=False)
    def docs() -> HTMLResponse:
        return scalar_page(app.openapi_url, app.title)
