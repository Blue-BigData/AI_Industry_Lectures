"""
routers/ai.py – AI 분석 결과 수신 및 배포된 외부 AI 서비스 연동 API
"""

from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, Path, Query, UploadFile

from schemas.auth import AuthUserOut
from services.auth_service import get_current_user

from schemas.ai import (
    AIAnalysisRequest,
    AIAnalysisResponse,
    AIEdgesBatchRequest,
    AIEdgesSyncResponse,
    AIGraphRecomputeResponse,
    AIKeywordsApplyRequest,
    AIKeywordsApplyResponse,
    AIKeywordsResolveResponse,
    AIRecommendRequest,
    AIRecommendResponse,
    RemoteAIAnalyzeResponse,
    RemoteAIHealthResponse,
)
from schemas.common import MessageResponse
from schemas.photo import KeywordOut
from services import ai_service, graph_service

router = APIRouter(prefix="/api/ai", tags=["AI"])


# ──────────────────────────────────────────────
# 배포된 외부 AI 서비스 직접 호출 연동 엔드포인트
# ──────────────────────────────────────────────

@router.get(
    "/health",
    response_model=RemoteAIHealthResponse,
    summary="외부 AI 서비스 상태 확인",
    description="배포된 AI API의 /health 엔드포인트를 호출해 모델 로딩 상태를 확인한다.",
)
def remote_ai_health() -> RemoteAIHealthResponse:
    return ai_service.get_remote_ai_health()


@router.get(
    "/keywords/resolve",
    response_model=AIKeywordsResolveResponse,
    summary="사용자 키워드 미리보기 및 추천 조회",
    description="외부 AI API(/ai/keywords/resolve)에 요청해 입력 키워드에 대한 정규화 및 추천 목록을 조회한다.",
)
def resolve_ai_keyword(
    text: str = Query(..., min_length=1, description="미리보기할 사용자 키워드"),
) -> AIKeywordsResolveResponse:
    return ai_service.resolve_keyword_via_ai(text)


@router.post(
    "/photos/{photoId}/analyze",
    response_model=RemoteAIAnalyzeResponse,
    summary="외부 AI 서비스로 사진 분석 실행 및 저장",
    description=(
        "DB에 등록된 사진(또는 함께 전달한 파일)을 외부 AI API(/ai/upload)에 전송해 "
        "유해성 검사, 임베딩(768차원), 키워드 추출 결과를 받아 DB와 연결 관계를 갱신한다."
    ),
)
async def analyze_photo_with_remote_ai(
    photoId: int = Path(..., gt=0, description="분석할 사진 ID"),
    keywords: str = Form("", description="쉼표로 구분한 사용자 키워드"),
    recompute_edges: bool = Form(True, description="분석 후 외부 AI API로 유사도 엣지 재계산 여부"),
    file: Optional[UploadFile] = File(None, description="선택: 직접 전달할 이미지 파일 (미전달 시 Blob에서 조회)"),
    current_user: AuthUserOut = Depends(get_current_user),
) -> RemoteAIAnalyzeResponse:
    return await ai_service.analyze_photo_via_ai(
        photo_id=photoId,
        user_id=current_user.id,
        keywords=keywords,
        file=file,
        recompute_edges=recompute_edges,
    )


@router.post(
    "/photos/{photoId}/keywords/apply",
    response_model=AIKeywordsApplyResponse,
    summary="외부 AI API를 통한 키워드 추가·추천 수락·삭제",
    description="외부 AI API(/ai/keywords/apply)를 호출해 사진의 키워드를 변경하고 DB에 동기화한다.",
)
def apply_photo_keywords_with_remote_ai(
    body: AIKeywordsApplyRequest,
    photoId: int = Path(..., gt=0, description="대상 사진 ID"),
    current_user: AuthUserOut = Depends(get_current_user),
) -> AIKeywordsApplyResponse:
    return ai_service.apply_keywords_via_ai(photo_id=photoId, user_id=current_user.id, body=body)


@router.post(
    "/photos/{photoId}/edges",
    response_model=AIEdgesSyncResponse,
    summary="외부 AI API로 사진 1장의 연결 관계 계산 및 저장",
    description="외부 AI API(/ai/edges)를 호출해 대상 사진의 키워드/유사도 기반 연결(최대 6개)을 계산해 저장한다.",
)
def sync_photo_edges_with_remote_ai(
    photoId: int = Path(..., gt=0, description="대상 사진 ID"),
    current_user: AuthUserOut = Depends(get_current_user),
) -> AIEdgesSyncResponse:
    return ai_service.sync_photo_edges_via_ai(photo_id=photoId, user_id=current_user.id)


@router.post(
    "/graph/recompute",
    response_model=AIGraphRecomputeResponse,
    summary="외부 AI API로 전체 그래프 연결 재계산",
    description="외부 AI API(/ai/graph)에 DB 사진 데이터를 전달해 전체 연결 관계를 재계산하고 저장한다.",
)
def recompute_graph_with_remote_ai(
    current_user: AuthUserOut = Depends(get_current_user),
) -> AIGraphRecomputeResponse:
    return ai_service.recompute_graph_via_ai(user_id=current_user.id)


@router.post(
    "/recommend",
    response_model=AIRecommendResponse,
    summary="외부 AI API 기반 전시장 추천 사진 조회",
    description="외부 AI API(/ai/recommend)를 호출해 특정 키워드/주제에 맞는 추천 사진 목록을 반환한다.",
)
def recommend_photos_with_remote_ai(
    body: AIRecommendRequest,
    current_user: AuthUserOut = Depends(get_current_user),
) -> AIRecommendResponse:
    # 추천 대상 사진은 토큰에서 확인한 사용자 ID로만 제한한다.
    return ai_service.recommend_photos_via_ai(body, user_id=current_user.id)


# ──────────────────────────────────────────────
# 기존 수동 분석 결과 수신 및 키워드 조회 엔드포인트
# ──────────────────────────────────────────────

@router.post(
    "/analysis",
    response_model=AIAnalysisResponse,
    summary="AI 분석 결과 직접 수신 및 저장",
    description=(
        "이미 계산된 사진 임베딩 벡터와 키워드/점수 JSON을 직접 전달받아 저장하고, "
        "옵션에 따라 코사인 유사도 엣지를 갱신한다."
    ),
)
def receive_ai_analysis(
    body: AIAnalysisRequest,
    current_user: AuthUserOut = Depends(get_current_user),
) -> AIAnalysisResponse:
    return ai_service.process_ai_analysis(body, user_id=current_user.id)


@router.post(
    "/edges",
    response_model=MessageResponse,
    summary="AI 유사도 엣지 일괄 저장",
    description="외부에서 계산한 사진 간 유사도 연결 관계를 일괄 저장한다.",
)
def save_ai_edges(
    body: AIEdgesBatchRequest,
    current_user: AuthUserOut = Depends(get_current_user),
) -> MessageResponse:
    count = graph_service.upsert_edges_batch(
        body.edges,
        user_id=current_user.id,
        bidirectional=body.bidirectional,
    )
    return MessageResponse(message=f"{count}건의 AI 유사도 엣지가 저장되었습니다.")


@router.get(
    "/keywords",
    response_model=List[KeywordOut],
    summary="등록된 전체 키워드 목록 조회",
)
def list_keywords(
    category: Optional[str] = Query(None, description="키워드 카테고리 필터"),
) -> List[KeywordOut]:
    return ai_service.list_keywords(category=category)
