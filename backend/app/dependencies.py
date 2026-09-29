"""FastAPI-specific dependencies. Kept separate from app.services on purpose."""
from collections.abc import AsyncIterator

from fastapi import Request
from psycopg import AsyncConnection

from .config import Settings


async def get_conn(request: Request) -> AsyncIterator[AsyncConnection]:
    async with request.app.state.pool.connection() as conn:
        yield conn


def get_settings(request: Request) -> Settings:
    return request.app.state.settings
