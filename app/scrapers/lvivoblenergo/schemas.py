from datetime import datetime

from pydantic import Field, TypeAdapter

from app.scrapers import AliasedModel


class MenuItem(AliasedModel):
    html: str = Field(alias="rawHtml")


class NewsItem(AliasedModel):
    title: str = Field(alias="name")
    published: datetime = Field(alias="date")


MENU_ITEM_ADAPTER = TypeAdapter(MenuItem)
NEWS_ADAPTER = TypeAdapter(list[NewsItem])
