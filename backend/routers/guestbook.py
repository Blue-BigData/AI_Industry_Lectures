"""
routers/guestbook.py – 전시장 방명록 작성 및 조회 API
"""

from __future__ import annotations

from typing import List

from fastapi import APIRouter, Path, Query

from schemas.guestbook import GuestbookCreate, GuestbookOut
from services import guestbook_service

router = APIRouter(prefix="/api/exhibitions", tags=["Guestbook"])


@router.post(
    "/{exhibitionId}/guestbook",
    response_model=GuestbookOut,
    status_code=201,
    summary="방명록 작성",
)
def create_guestbook(
    body: GuestbookCreate,
    exhibitionId: int = Path(..., gt=0, description="전시장 ID"),
) -> GuestbookOut:
    return guestbook_service.create_guestbook(exhibitionId, body)


@router.get(
    "/{exhibitionId}/guestbook",
    response_model=List[GuestbookOut],
    summary="방명록 목록 조회",
)
def list_guestbook(
    exhibitionId: int = Path(..., gt=0, description="전시장 ID"),
    skip: int = Query(0, ge=0, description="건너뛸 레코드 수"),
    limit: int = Query(20, ge=1, le=100, description="조회할 최대 개수"),
) -> List[GuestbookOut]:
    return guestbook_service.list_guestbook(exhibitionId, skip=skip, limit=limit)
