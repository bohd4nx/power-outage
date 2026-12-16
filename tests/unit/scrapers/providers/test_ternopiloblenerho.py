import logging

import pytest

from app.scrapers.ternopiloblenerho import warn_if_published
from app.scrapers.ternopiloblenerho.constants import API_URL, HEADERS
from tests.support.http import FakeHttp

EMPTY = '{"hydra:member": [{"value": ""}]}'
PUBLISHED = '{"hydra:member": [{"value": "/media/2026/12/a_GPV.png"}]}'


def url(key: str) -> str:
    return f"{API_URL}?option_key={key}"


class TestWarnIfPublished:
    async def test_empty_options_stay_quiet(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        http = FakeHttp(
            {url("pw_gpv_image_today"): EMPTY, url("pw_gpv_image_tomorrow"): EMPTY}
        )

        with caplog.at_level(logging.INFO):
            await warn_if_published(http)

        assert caplog.records == []
        assert http.headers[url("pw_gpv_image_today")] == HEADERS

    async def test_a_published_image_is_a_warning_naming_the_key(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        http = FakeHttp(
            {
                url("pw_gpv_image_today"): PUBLISHED,
                url("pw_gpv_image_tomorrow"): EMPTY,
            }
        )

        await warn_if_published(http)

        warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
        assert len(warnings) == 1
        assert warnings[0].getMessage() == (
            "ternopiloblenerho/pw_gpv_image_today: option is no longer empty, save "
            "the file as a sample and write the parser"
        )

    async def test_a_broken_answer_is_logged_and_does_not_stop_the_check(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        http = FakeHttp(
            {url("pw_gpv_image_today"): "{}", url("pw_gpv_image_tomorrow"): EMPTY}
        )

        with caplog.at_level(logging.INFO):
            await warn_if_published(http)

        assert [r.levelno for r in caplog.records] == [logging.WARNING]
        assert caplog.messages[0].startswith(
            "ternopiloblenerho/pw_gpv_image_today: check failed: ParseError: "
        )
