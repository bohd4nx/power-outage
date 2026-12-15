import asyncio
from collections.abc import Iterable
from datetime import date

from app.notices import most_urgent
from app.regions import Region
from app.scrapers import HttpProvider, ScrapeResult, current_posts, schedule_from_posts
from app.scrapers.cherkasyoblenergo.constants import (
    API_URL,
    LIST_URL,
    POST_QUERY,
    SOURCE,
)
from app.scrapers.cherkasyoblenergo.methods import (
    find_alert_slugs,
    find_slugs,
    parse_alert,
    parse_post,
)


class CherkasyService(HttpProvider):
    source = SOURCE
    regions = (Region.CHERKASY,)

    async def scrape(self, region: Region) -> ScrapeResult:
        current = self.clock()
        listing = await self.http.get_json(LIST_URL)
        texts, alerts = await asyncio.gather(
            self.get_posts(find_slugs(listing, current)),
            self.get_posts(find_alert_slugs(listing, current)),
        )
        posts = current_posts((parse_post(text, current) for text in texts), current)
        result = schedule_from_posts(region, posts, current.date())
        notices = [
            notice
            for notice in (
                result.notice,
                *(parse_alert(text, region, current) for text in alerts),
            )
            if notice
        ]
        notices.sort(key=lambda notice: notice.applies_on or date.min, reverse=True)
        return ScrapeResult(schedule=result.schedule, notice=most_urgent(notices))

    async def get_posts(self, slugs: Iterable[str]) -> list[str]:
        return await asyncio.gather(
            *(self.http.get_json(f"{API_URL}/{slug}?{POST_QUERY}") for slug in slugs)
        )
