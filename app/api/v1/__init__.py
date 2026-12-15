from fastapi import APIRouter

from app.api.v1 import notices, regions, schedules, sources

v1_router = APIRouter(prefix="/v1")
v1_router.include_router(regions.router)
v1_router.include_router(notices.router)
v1_router.include_router(schedules.router)
v1_router.include_router(sources.router)

__all__ = ["v1_router"]
