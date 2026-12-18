from app.scrapers.client.base import BaseClient
from app.scrapers.client.methods import looks_like_json
from app.scrapers.client.provider import HttpProvider
from app.scrapers.client.service import ScrapeClient

__all__ = ["BaseClient", "HttpProvider", "ScrapeClient", "looks_like_json"]
