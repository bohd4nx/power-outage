from datetime import datetime

from pydantic import AliasPath, BaseModel, Field, TypeAdapter

from app.scrapers import AliasedModel


class PostItem(AliasedModel):
    slug: str
    title: str
    published_at: datetime = Field(alias="publishedAt")


class PostList(BaseModel):
    items: list[PostItem] = Field(validation_alias=AliasPath("data", "content"))


class Post(AliasedModel):
    title: str
    content: str
    published_at: datetime = Field(alias="publishedAt")


class PostResponse(BaseModel):
    data: Post


POST_LIST_ADAPTER = TypeAdapter(PostList)
POST_ADAPTER = TypeAdapter(PostResponse)
