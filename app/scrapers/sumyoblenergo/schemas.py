from datetime import datetime

from pydantic import AliasPath, BaseModel, Field, TypeAdapter

from app.scrapers import AliasedModel


class Category(BaseModel):
    name: str


class NewsItem(AliasedModel):
    title: str
    categories: list[Category]
    content: str = Field(validation_alias=AliasPath("content", "content"))
    created_at: datetime = Field(alias="createdAt")


class NewsResponse(AliasedModel):
    items: list[NewsItem] = Field(validation_alias=AliasPath("data", "data"))


NEWS_ADAPTER = TypeAdapter(NewsResponse)
