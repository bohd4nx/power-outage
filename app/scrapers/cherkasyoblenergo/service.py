import asyncio

from app.regions import Region
from app.scrapers import HttpProvider, ScrapeResult, current_posts, schedule_from_posts
from app.scrapers.cherkasyoblenergo.constants import (
    API_URL,
    LIST_URL,
    POST_QUERY,
    SOURCE,
)
from app.scrapers.cherkasyoblenergo.methods import (
    find_slugs,
    parse_post,
)


class CherkasyService(HttpProvider):
    source = SOURCE
    regions = (Region.CHERKASY,)

    async def scrape(self, region: Region) -> ScrapeResult:
        current = self.clock()
        listing = await self.client.get_json(LIST_URL)
        texts = await asyncio.gather(
            *(
                self.client.get_json(f"{API_URL}/{slug}?{POST_QUERY}")
                for slug in find_slugs(listing, current)
            )
        )
        posts = current_posts((parse_post(text, current) for text in texts), current)
        return schedule_from_posts(region, posts)
