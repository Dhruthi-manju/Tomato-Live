import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import RedirectResponse

from app.api import auth, eval, orders, payments, riders, support
from app.core.database import engine
from app.core.logging_config import configure_logging
from app.core.redis import close_redis, init_redis

# Configure application logging
configure_logging()

logger = logging.getLogger("tomato_live")


@asynccontextmanager
async def lifespan(app: FastAPI):

    logger.info("Starting Tomato Live application")

    try:
        # Initialize Redis connection
        await init_redis()

        logger.info("Redis connection established")

        # Application runs while yielding control to FastAPI
        yield

    finally:
        # Close resources during application shutdown
        logger.info("Shutting down Tomato Live application")

        await close_redis()
        await engine.dispose()

        logger.info("Application shutdown completed")


# Create FastAPI application
app = FastAPI(
    title="Tomato Live",
    lifespan=lifespan,
)


# Register API routers
app.include_router(auth.router)
app.include_router(orders.router)
app.include_router(riders.router)
app.include_router(eval.router)
app.include_router(payments.router)
app.include_router(support.router)


@app.get("/", include_in_schema=False)
async def root():
    return RedirectResponse(url="/docs")


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "service": "Tomato Live",
    }
