"""Municipal boundary display API."""
from fastapi import APIRouter, Depends, HTTPException
from psycopg.errors import UndefinedTable
from ..schemas.municipalities import MunicipalityCollection
from ..dependencies import get_conn
from ..services.municipalities import list_municipalities

router = APIRouter(prefix='/api/v1/municipalities', tags=['municipalities'])


@router.get('', response_model=MunicipalityCollection)
async def municipalities(conn=Depends(get_conn)):
    try:
        return await list_municipalities(conn)
    except UndefinedTable as exc:
        raise HTTPException(503, 'Municipal boundaries have not been imported.') from exc
