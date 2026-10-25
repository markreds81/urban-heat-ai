"""FastAPI application factory.

This module is the only place that wires app.services/app.db to HTTP. A
future AI module must not import from here or from fastapi/starlette at all;
it should depend on app.services and app.db directly (see backend/README.md,
"AI module boundary").
"""
from __future__ import annotations

from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from . import db
from .config import Settings
from .errors import ArtifactError, NotFoundError, ValidationError
from .routers import health, meteo, municipalities, suhi

logger = logging.getLogger('uhai.api')


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        pool = db.create_pool(settings)
        await pool.open()
        app.state.pool = pool
        app.state.settings = settings
        try:
            yield
        finally:
            await pool.close()

    app = FastAPI(title='UHAI meteo API', version='0.1.0', lifespan=lifespan)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=['GET'],
        allow_headers=['*'],
    )

    @app.exception_handler(NotFoundError)
    async def _not_found(request: Request, exc: NotFoundError) -> JSONResponse:
        return JSONResponse(status_code=404, content={'detail': str(exc)})

    @app.exception_handler(ValidationError)
    async def _invalid(request: Request, exc: ValidationError) -> JSONResponse:
        return JSONResponse(status_code=422, content={'detail': str(exc)})

    @app.exception_handler(ArtifactError)
    async def _artifact(request: Request, exc: ArtifactError) -> JSONResponse:
        return JSONResponse(status_code=500, content={'detail': str(exc)})

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        logger.exception('unhandled error while serving %s %s', request.method, request.url.path)
        return JSONResponse(status_code=500, content={'detail': 'internal server error'})

    app.include_router(health.router)
    app.include_router(meteo.router)
    app.include_router(municipalities.router)
    app.include_router(suhi.router)
    return app


app = create_app()
