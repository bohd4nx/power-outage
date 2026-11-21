from fastapi import APIRouter

from app.api.v1 import regions

v1_router = APIRouter(prefix="/v1")
v1_router.include_router(regions.router)

__all__ = ["v1_router"]
