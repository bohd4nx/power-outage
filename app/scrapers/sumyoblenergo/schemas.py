from datetime import date, datetime

from pydantic import Field, TypeAdapter

from app.scrapers import AliasedModel


class Category(AliasedModel):
    name: str


class Content(AliasedModel):
    text: str = Field(alias="content")


class Post(AliasedModel):
    """`day` — доба, на яку написано допис, а не коли його опубліковано."""

    day: date = Field(alias="date")
    created_at: datetime = Field(alias="createdAt")
    updated_at: datetime = Field(alias="updatedAt")
    categories: list[Category]
    content: Content


class NewsPage(AliasedModel):
    posts: list[Post] = Field(alias="data")


NEWS_ADAPTER = TypeAdapter(NewsPage)
