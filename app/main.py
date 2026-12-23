from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from app.api import api_router
from app.api.docs import SERVERS, TAGS, description, register_docs
from app.api.errors import register_exception_handlers
from app.core import setup_logging
from app.database import engine
from app.utils.caching import HeadAsGet


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    setup_logging()
    yield
    await engine.dispose()


app = FastAPI(
    title="Ukraine Power Outage API",
    description=description(),
    version="0.1.0",
    openapi_tags=TAGS,
    servers=SERVERS,
    docs_url=None,
    redirect_slashes=False,
    lifespan=lifespan,
)
register_exception_handlers(app)
register_docs(app)
app.add_middleware(GZipMiddleware, minimum_size=1024)
app.add_middleware(HeadAsGet)
# Публічний API лише для читання: будь-який сайт може його запитувати, а ETag має
# бути видимим для JavaScript, щоб працював If-None-Match.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "HEAD"],
    allow_headers=["If-None-Match"],
    expose_headers=["ETag"],
)
app.include_router(api_router)
