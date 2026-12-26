
from sqlalchemy.ext.asyncio import (
    create_async_engine,
    AsyncSession,
    async_sessionmaker
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import get_settings


settings = get_settings()

print(
    "DATABASE DIAGNOSTICS:",
    {
        "scheme": settings.DATABASE_URL.split("://", 1)[0]
        if "://" in settings.DATABASE_URL else "INVALID",
        "starts_with_asyncpg": settings.DATABASE_URL.startswith(
            "postgresql+asyncpg://"
        ),
        "leading_whitespace": settings.DATABASE_URL
        != settings.DATABASE_URL.lstrip(),
    },
)
# Create one shared asynchronous database engine
engine = create_async_engine(
    settings.DATABASE_URL,
    echo=False,
    pool_pre_ping=True
)


# Factory for creating database sessions
AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False
)


# Base class for all database models
class Base(DeclarativeBase):
    pass


# Database dependency for FastAPI endpoints
async def get_db():

    async with AsyncSessionLocal() as session:

        try:
            yield session

        except Exception:
            await session.rollback()
            raise
