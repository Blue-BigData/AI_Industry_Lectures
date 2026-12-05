"""
routers/photos.py – 사진 업로드, 조회, 삭제 및 키워드 관리 API
"""

from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, Path, Query, UploadFile

from schemas.auth import AuthUserOut
from schemas.common import MessageResponse
from schemas.photo import (
    KeywordsPatchRequest,
    KeywordsPatchResponse,
    PhotoCreate,
    PhotoDetail,
    PhotoOut,
)
from services import photo_service
from services.auth_service import get_current_user

router = APIRouter(prefix="/api/photos", tags=["Photos"])


@router.post(
    "",
    response_model=PhotoDetail,
    status_code=201,
    summary="사진 업로드",
    description=(
        "이미지 파일을 받아 AI 유해성 검사 및 자동 분석(설정된 경우)을 수행한 뒤 "
        "Azure Blob Storage에 원본과 썸네일을 저장하고 DB에 등록한다."
    ),
)
async def upload_photo(
    file: UploadFile = File(..., description="업로드할 이미지 파일 (jpg, png, webp, gif, bmp)"),
    nickname: Optional[str] = Form(None, max_length=50, description="업로더 닉네임"),
    keywords: Optional[str] = Form(None, max_length=500, description="쉼표로 구분한 사용자 키워드"),
    auto_analyze: bool = Form(True, description="외부 AI 서비스 연동 시 자동 유해성 검사 및 분석 수행 여부"),
    current_user: AuthUserOut = Depends(get_current_user),
) -> PhotoDetail:
    effective_nickname = current_user.nickname
    return await photo_service.create_photo_from_upload(
        file=file,
        nickname=effective_nickname,
        keywords=keywords,
        auto_analyze=auto_analyze,
        user_id=current_user.id,
    )


@router.post(
    "/register",
    response_model=PhotoOut,
    status_code=201,
    summary="사진 메타데이터 직접 등록",
    description="이미 업로드된 Blob 경로 메타데이터를 직접 DB에 등록한다.",
)
def register_photo(
    body: PhotoCreate,
    current_user: AuthUserOut = Depends(get_current_user),
) -> PhotoOut:
    return photo_service.register_photo_metadata(body, user_id=current_user.id)


@router.get(
    "",
    response_model=List[PhotoDetail],
    summary="사진 목록 조회",
    description="등록된 사진 목록을 페이지네이션 및 선택적 키워드/닉네임 필터와 함께 조회한다.",
)
def list_photos(
    skip: int = Query(0, ge=0, description="건너뛸 레코드 수"),
    limit: int = Query(100, ge=1, le=200, description="조회할 최대 개수"),
    keyword: Optional[str] = Query(None, description="필터링할 한국어 키워드"),
    nickname: Optional[str] = Query(None, description="필터링할 업로더 닉네임"),
    current_user: AuthUserOut = Depends(get_current_user),
) -> List[PhotoDetail]:
    return photo_service.list_photos(
        skip=skip,
        limit=limit,
        keyword=keyword,
        nickname=nickname,
        user_id=current_user.id,
    )


@router.get(
    "/{photoId}",
    response_model=PhotoDetail,
    summary="사진 상세 조회",
    description="특정 사진의 정보 및 연결된 키워드 목록을 조회한다.",
)
def get_photo(
    photoId: int = Path(..., gt=0, description="사진 ID"),
    current_user: AuthUserOut = Depends(get_current_user),
) -> PhotoDetail:
    return photo_service.get_photo_detail(photoId, user_id=current_user.id)


@router.delete(
    "/{photoId}",
    response_model=MessageResponse,
    summary="사진 삭제",
    description="사진 정보, 연결된 그래프 엣지/키워드 및 Blob Storage 파일을 삭제한다.",
)
def delete_photo(
    photoId: int = Path(..., gt=0, description="사진 ID"),
    current_user: AuthUserOut = Depends(get_current_user),
) -> MessageResponse:
    photo_service.delete_photo(photoId, user_id=current_user.id)
    return MessageResponse(message="삭제 완료")


@router.patch(
    "/{photoId}/keywords",
    response_model=KeywordsPatchResponse,
    summary="사진 키워드 수정 및 사용자 키워드 추가",
    description="사진에 연결된 키워드 점수를 수정하거나 신규/기존 사용자 키워드를 추가한다.",
)
def patch_photo_keywords(
    body: KeywordsPatchRequest,
    photoId: int = Path(..., gt=0, description="사진 ID"),
    current_user: AuthUserOut = Depends(get_current_user),
) -> KeywordsPatchResponse:
    return photo_service.patch_photo_keywords(photoId, body, user_id=current_user.id)


@router.delete(
    "/{photoId}/keywords/{keywordId}",
    response_model=MessageResponse,
    summary="사진 키워드 연결 해제",
    description="특정 사진에서 지정한 키워드 연결을 제거한다.",
)
def delete_photo_keyword(
    photoId: int = Path(..., gt=0, description="사진 ID"),
    keywordId: int = Path(..., gt=0, description="키워드 ID"),
    current_user: AuthUserOut = Depends(get_current_user),
) -> MessageResponse:
    photo_service.delete_photo_keyword(photoId, keywordId, user_id=current_user.id)
    return MessageResponse(message="키워드 연결 삭제 완료")
