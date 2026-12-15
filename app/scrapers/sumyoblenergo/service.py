from app.regions import Region
from app.scrapers import HttpProvider, ScrapeResult
from app.scrapers.sumyoblenergo.constants import SOURCE, URL
from app.scrapers.sumyoblenergo.methods import extract_notice


class SumyService(HttpProvider):
    """Суми не публікують на сайті годин по чергах, лише новини про графіки та екстрені
    відключення, що діють: оголошення без графіка.
    """

    source = SOURCE
    regions = (Region.SUMY,)

    async def scrape(self, region: Region) -> ScrapeResult:
        news = await self.http.get_json(URL)
        return ScrapeResult(notice=extract_notice(news, region, self.clock()))
