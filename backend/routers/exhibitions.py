"""
routers/exhibitions.py – 전시장 생성, 조회, 수정, 삭제 API
"""

from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, Path, Query

from schemas.auth import AuthUserOut
from schemas.common import MessageResponse
from schemas.exhibition import (
    ExhibitionCreate,
    ExhibitionDetail,
    ExhibitionOut,
    ExhibitionPatch,
)
from services import exhibition_service
from services.auth_service import get_optional_user

router = APIRouter(prefix="/api/exhibitions", tags=["Exhibitions"])


@router.post(
    "",
    response_model=ExhibitionDetail,
    status_code=201,
    summary="전시장 생성",
    description="새 전시장을 생성한다. 사진은 최대 6장까지 등록할 수 있다.",
)
def create_exhibition(
    body: ExhibitionCreate,
    current_user: Optional[AuthUserOut] = Depends(get_optional_user),
) -> ExhibitionDetail:
    return exhibition_service.create_exhibition(
        body,
        default_nickname=current_user.nickname if current_user else None,
    )


@router.get(
    "",
    response_model=List[ExhibitionOut],
    summary="전시장 목록 조회",
)
def list_exhibitions(
    skip: int = Query(0, ge=0, description="건너뛸 레코드 수"),
    limit: int = Query(20, ge=1, le=100, description="조회할 최대 개수"),
    keyword: Optional[str] = Query(None, description="전시장 주제 키워드 필터"),
    nickname: Optional[str] = Query(None, description="작성자 닉네임 필터"),
) -> List[ExhibitionOut]:
    return exhibition_service.list_exhibitions(
        skip=skip,
        limit=limit,
        keyword=keyword,
        nickname=nickname,
    )


@router.get(
    "/{exhibitionId}",
    response_model=ExhibitionDetail,
    summary="전시장 상세 조회",
)
def get_exhibition(
    exhibitionId: int = Path(..., gt=0, description="전시장 ID"),
) -> ExhibitionDetail:
    return exhibition_service.get_exhibition(exhibitionId)


@router.patch(
    "/{exhibitionId}",
    response_model=ExhibitionDetail,
    summary="전시장 수정",
    description="전시장 메타데이터 및 사진 목록(최대 6장)을 수정한다.",
)
def patch_exhibition(
    body: ExhibitionPatch,
    exhibitionId: int = Path(..., gt=0, description="전시장 ID"),
) -> ExhibitionDetail:
    return exhibition_service.patch_exhibition(exhibitionId, body)


@router.delete(
    "/{exhibitionId}",
    response_model=MessageResponse,
    summary="전시장 삭제",
)
def delete_exhibition(
    exhibitionId: int = Path(..., gt=0, description="전시장 ID"),
) -> MessageResponse:
    exhibition_service.delete_exhibition(exhibitionId)
    return MessageResponse(message="삭제 완료")
