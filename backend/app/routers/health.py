"""Liveness and readiness. No /api/v1 prefix, per the sprint's endpoint list."""
from fastapi import APIRouter, Request, Response, status

from .. import db

router = APIRouter(tags=['health'])


@router.get('/health')
async def health() -> dict:
    """Process liveness only; never touches the database."""
    return {'status': 'ok'}


@router.get('/ready')
async def ready(request: Request, response: Response) -> dict:
    """Database and required uhai schema/tables reachability."""
    if await db.is_ready(request.app.state.pool):
        return {'status': 'ready'}
    response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {'status': 'unavailable'}
