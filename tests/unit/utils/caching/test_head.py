from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.utils.caching import HeadAsGet, etag_response


def build_client() -> TestClient:
    app = FastAPI()
    app.add_middleware(HeadAsGet)

    @app.get("/data")
    def read() -> object:
        return etag_response(b'{"a": 1}', None)

    @app.post("/data")
    def write() -> dict[str, str]:
        return {"method": "post"}

    return TestClient(app)


def test_head_returns_the_headers_of_get_without_a_body() -> None:
    client = build_client()
    got = client.get("/data")

    head = client.head("/data")

    assert (head.status_code, head.content, head.headers["ETag"]) == (
        200,
        b"",
        got.headers["ETag"],
    )


def test_head_keeps_the_content_length_of_get() -> None:
    client = build_client()
    got = client.get("/data")

    head = client.head("/data")

    assert head.headers["content-length"] == str(len(got.content))


def test_head_on_a_missing_route_is_404() -> None:
    assert build_client().head("/missing").status_code == 404


def test_other_methods_are_not_touched() -> None:
    response = build_client().post("/data")

    assert response.json() == {"method": "post"}


def test_lifespan_scopes_pass_through() -> None:
    with build_client() as client:
        assert client.get("/data").status_code == 200
