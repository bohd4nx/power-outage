from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, TypeAdapter

from app.utils.dates import KyivDatetime, Moment, now
from tests.support.constants import NOW


class Stamp(BaseModel):
    at: KyivDatetime


def test_the_same_moment_is_shown_with_the_kyiv_offset() -> None:
    moment = datetime(2026, 11, 16, 1, 0, tzinfo=UTC)

    shown = TypeAdapter(KyivDatetime).validate_python(moment)

    assert (shown == moment, shown.utcoffset()) == (True, timedelta(hours=2))


def test_summer_time_gets_its_own_offset() -> None:
    moment = datetime(2026, 7, 1, 1, 0, tzinfo=UTC)

    shown = TypeAdapter(KyivDatetime).validate_python(moment)

    assert shown.utcoffset() == timedelta(hours=3)


def test_it_is_serialized_with_the_kyiv_offset() -> None:
    stamp = Stamp(at=datetime(2026, 11, 16, 1, 0, tzinfo=UTC))

    assert stamp.model_dump_json() == '{"at":"2026-11-16T03:00:00+02:00"}'


class TestMoment:
    @pytest.fixture
    def app(self) -> FastAPI:
        app = FastAPI()

        @app.get("/moment")
        def moment(moment: Moment) -> str:
            return moment.isoformat()

        return app

    def test_it_is_the_current_time_by_default(self, app: FastAPI) -> None:
        before = now()

        shown = datetime.fromisoformat(TestClient(app).get("/moment").json())

        assert before <= shown <= now()

    def test_a_test_replaces_it_with_one_override_of_now(self, app: FastAPI) -> None:
        app.dependency_overrides[now] = lambda: NOW

        response = TestClient(app).get("/moment")

        assert datetime.fromisoformat(response.json()) == NOW
