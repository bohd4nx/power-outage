from fastapi import FastAPI

from app.api.docs.methods import build_openapi


def test_etag_headers_are_documented_only_for_v1_responses() -> None:
    app = FastAPI()

    @app.get("/v1/things")
    def things() -> dict[str, int]:
        return {}

    @app.get("/other")
    def other() -> dict[str, int]:
        return {}

    paths = build_openapi(app)["paths"]

    assert set(paths["/v1/things"]["get"]["responses"]["200"]["headers"]) == {
        "ETag",
        "Cache-Control",
    }
    assert "headers" not in paths["/other"]["get"]["responses"]["200"]
