from pydantic import Field, TypeAdapter

from app.scrapers import AliasedModel


class MenuItem(AliasedModel):
    html: str = Field(alias="rawHtml")


MENU_ITEM_ADAPTER = TypeAdapter(MenuItem)
