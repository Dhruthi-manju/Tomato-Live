import asyncio

from app.core.database import Base, engine
from app import models


async def initialize_database():
    print("Starting database initialization...")

    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    print("All SQLAlchemy tables created successfully.")

    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(initialize_database())
