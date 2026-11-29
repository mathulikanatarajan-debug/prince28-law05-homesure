"""FastAPI application factory."""

import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from homesure.api.logging_setup import setup_logging
from homesure.api.middleware import request_id_middleware
from homesure.api.routes import documents, health, llm
from homesure.config import Settings, get_settings
from homesure.db.session import make_engine, make_sessionmaker
from homesure.llm.gateway import LLMGateway

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = settings or get_settings()
    setup_logging(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = make_engine(settings)
        app.state.engine = engine
        app.state.session_factory = make_sessionmaker(engine)
        app.state.llm_gateway = LLMGateway(settings)

        try:
            try:
                with settings.data_file.open(encoding="utf-8") as file:
                    app.state.documents = json.load(file)
            except (OSError, json.JSONDecodeError):
                app.state.documents = None
                logger.exception(
                    "Could not load records from %s",
                    settings.data_file,
                )

            yield
        finally:
            await app.state.llm_gateway.close()
            await engine.dispose()

    app = FastAPI(title=settings.app_name, lifespan=lifespan)

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(
        request: Request,
        exc: StarletteHTTPException,
    ):
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "type": "about:blank",
                "title": "HTTP Error",
                "status": exc.status_code,
                "detail": exc.detail,
            },
            media_type="application/problem+json",
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request,
        exc: RequestValidationError,
    ):
        return JSONResponse(
            status_code=422,
            content={
                "type": "about:blank",
                "title": "Validation Error",
                "status": 422,
                "detail": exc.errors(),
            },
            media_type="application/problem+json",
        )

    app.dependency_overrides[get_settings] = lambda: settings
    app.include_router(llm.router)
    app.include_router(documents.router)
    app.include_router(health.router)

    app.middleware("http")(request_id_middleware)

    return app
