import pytest
from pydantic import ValidationError
from pydantic_settings import SettingsConfigDict

from app.core.config import Settings

URL = "postgresql+asyncpg://u:p@localhost/db"


class Isolated(Settings):
    """Без файлу `.env`, щоб тести не залежали від локального середовища."""

    model_config = SettingsConfigDict(env_file=None, extra="ignore")


def build(**values: object) -> Settings:
    return Isolated.model_validate(values)


def test_defaults_are_a_quiet_fifteen_minute_cycle() -> None:
    settings = build(DATABASE_URL=URL)

    assert (settings.DEBUG, settings.SCRAPE_INTERVAL_SECONDS) == (False, 1800)


def test_values_are_read_from_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", URL)
    monkeypatch.setenv("SCRAPE_INTERVAL_SECONDS", "60")
    monkeypatch.setenv("DEBUG", "true")

    settings = Isolated.model_validate({})

    assert (settings.SCRAPE_INTERVAL_SECONDS, settings.DEBUG) == (60, True)


@pytest.mark.parametrize("interval", [0, -1])
def test_the_interval_must_be_positive(interval: int) -> None:
    with pytest.raises(ValidationError, match="SCRAPE_INTERVAL_SECONDS"):
        build(DATABASE_URL=URL, SCRAPE_INTERVAL_SECONDS=interval)


def test_the_database_url_is_required(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with pytest.raises(ValidationError, match="DATABASE_URL"):
        Isolated.model_validate({})


def test_the_database_url_is_hidden_from_the_representation() -> None:
    settings = build(DATABASE_URL=URL)

    assert "u:p@" not in repr(settings)


def test_unrelated_variables_are_ignored() -> None:
    assert build(DATABASE_URL=URL, UNRELATED="x").DATABASE_URL.get_secret_value() == URL
