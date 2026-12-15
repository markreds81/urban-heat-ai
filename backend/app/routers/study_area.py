"""Study area outline API (visual reference for the map)."""
from fastapi import APIRouter, Depends, HTTPException

from ..dependencies import get_conn
from ..schemas.study_area import StudyAreaCollection
from ..services.study_area import StudyAreaUnavailable, study_area

router = APIRouter(prefix='/api/v1/study-area', tags=['study-area'])


@router.get('', response_model=StudyAreaCollection)
async def get_study_area(conn=Depends(get_conn)):
    try:
        return await study_area(conn)
    except StudyAreaUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
