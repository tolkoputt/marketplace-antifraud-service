from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from src.infrastructure.persistence.database import (
    create_engine,
    create_session_factory,
)
from src.presentation.api.dependencies import setup
from src.presentation.api.middleware import TraceIdMiddleware
from src.presentation.api.routes.internal import router as internal_router
from src.settings import Settings


def create_app() -> FastAPI:
    settings = Settings()
    engine = create_engine(settings)
    session_factory = create_session_factory(engine)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await engine.dispose()

    app = FastAPI(title="Antifraud Service", lifespan=lifespan)
    app.add_middleware(TraceIdMiddleware)
    setup(session_factory)
    app.include_router(internal_router)

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app
