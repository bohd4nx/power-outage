import asyncio
import json
from datetime import date, datetime

from app.regions import Region
from app.scrapers import DayPost, HttpProvider, ScrapeResult, schedule_from_posts
from app.scrapers.poltavaoblenergo.constants import DATE_FORMAT, SOURCE, URL
from app.scrapers.poltavaoblenergo.methods import parse_answer
from app.utils.dates import today_and_tomorrow


class PoltavaService(HttpProvider):
    source = SOURCE
    regions = (Region.POLTAVA,)

    async def scrape(self, region: Region) -> ScrapeResult:
        current = self.clock()
        days = await asyncio.gather(
            *(self.read_day(day, current) for day in today_and_tomorrow(current.date()))
        )
        return schedule_from_posts(
            region, [post for post in days if post], current.date()
        )

    async def read_day(self, day: date, current: datetime) -> DayPost | None:
        seldate = json.dumps({"date_in": day.strftime(DATE_FORMAT)})
        # Порожня відповідь — доба без публікації, тож перевірки на WAF тут немає;
        # зміну розмітки видасть `parse_answer`.
        answer = await self.http.post_text(
            URL, {"seldate": seldate}, is_valid=lambda _: True
        )
        return parse_answer(answer, day, current)
