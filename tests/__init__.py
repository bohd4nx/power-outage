import os

# Застосунок читає налаштування під час імпорту; справжня база тут не потрібна.
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test:test@localhost/test")
