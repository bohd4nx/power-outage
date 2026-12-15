import asyncio
from collections.abc import Callable
from datetime import datetime

from app.regions import Region
from app.scrapers.client import HttpProvider, ScrapeClient
from app.scrapers.posts.methods import current_posts, schedule_from_posts
from app.scrapers.posts.schemas import PostSite
from app.scrapers.schemas import ScrapeResult
from app.utils.dates import now


class PostsService(HttpProvider):
    def __init__(
        self,
        http: ScrapeClient,
        site: PostSite,
        clock: Callable[[], datetime] = now,
    ) -> None:
        super().__init__(http, clock)
        self.site = site
        self.source = site.source
        self.regions = (site.region,)

    async def scrape(self, region: Region) -> ScrapeResult:
        site, current = self.site, self.clock()
        urls = (site.index_url or site.url, *site.more_index_urls)
        index = "\n".join(
            await asyncio.gather(
                *(self.http.get_page(url, site.index_marker) for url in urls)
            )
        )
        pages = await asyncio.gather(
            *(
                self.http.get_page(site.url + path, site.post_marker)
                for path in site.find(index, current)
            )
        )
        posts = current_posts((site.parse(page, current) for page in pages), current)
        return schedule_from_posts(region, posts, current.date())
