from typing import ClassVar

from app.scrapers import BaseClient
from tests.support.http import ImageHttp, PostHttp

URL = "https://example.test/api"


class AcceptingClient(BaseClient):
    headers: ClassVar[dict[str, str]] = {"Accept": "application/json"}


class TestBaseClient:
    async def test_json_requests_carry_the_operator_headers_and_the_extra_ones(
        self,
    ) -> None:
        http = PostHttp({"*": "{}"}, {URL: "{}"})
        client = AcceptingClient(http)

        await client.get_json(URL, headers={"X-Key": "1"})
        await client.post_json(URL, {"a": 1}, {"X-Key": "2"})

        assert http.headers[URL] == {"Accept": "application/json", "X-Key": "1"}
        assert http.posts == [
            (URL, {"a": 1}, {"Accept": "application/json", "X-Key": "2"})
        ]

    async def test_a_client_without_headers_sends_none(self) -> None:
        http = PostHttp({"*": "{}"}, {URL: "{}"})
        client = BaseClient(http)

        await client.get_json(URL)
        await client.post_json(URL, {})

        assert http.headers[URL] is None
        assert http.posts == [(URL, {}, None)]

    async def test_pages_forms_and_images_keep_the_browser_headers(self) -> None:
        http = ImageHttp({URL: "<p>marker</p>"}, {URL: b"\x89PNG body"})
        post = PostHttp({"*": "text"})
        client = AcceptingClient(http)

        assert await client.get_page(URL, "marker") == "<p>marker</p>"
        assert await client.get_bytes(URL, signature=b"\x89PNG") == b"\x89PNG body"
        assert (
            await AcceptingClient(post).post_text(URL, {"x": 1}, is_valid=bool)
            == "text"
        )
        assert post.posts == [(URL, {"x": 1}, None)]
