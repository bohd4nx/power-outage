from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.constants import ROOT


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    DEBUG: bool = False
    SCRAPE_INTERVAL_SECONDS: int = Field(default=1800, gt=0)
    DATABASE_URL: SecretStr


# Значення беруться з оточення та `.env`; `Settings()` mypy відхиляє, бо бачить поля
# обов'язковими аргументами конструктора.
settings = Settings.model_validate({})
