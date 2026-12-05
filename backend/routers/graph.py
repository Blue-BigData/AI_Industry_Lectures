"""
routers/graph.py – 그래프 데이터 및 유사 사진 조회 API
"""

from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, Path, Query

from schemas.auth import AuthUserOut
from services.auth_service import get_current_user

from schemas.ai import AIEdgesBatchRequest
from schemas.common import MessageResponse
from schemas.graph import GraphOut, KeywordGraphOut, RelatedPhoto
from services import graph_service

router = APIRouter(tags=["Graph"])


@router.get(
    "/api/graph",
    response_model=GraphOut,
    summary="전체 그래프 조회",
    description="사진 노드, 키워드 노드, 사진 간 유사도 엣지 및 사진-키워드 연결 관계를 조회한다.",
)
def get_graph(
    keyword: Optional[str] = Query(None, description="특정 한국어 키워드로 서브그래프 필터링"),
    min_weight: float = Query(0.0, ge=0.0, le=1.0, description="최소 유사도 엣지 가중치"),
    include_keywords: bool = Query(True, description="키워드 노드 및 연결 관계 포함 여부"),
    current_user: AuthUserOut = Depends(get_current_user),
) -> GraphOut:
    return graph_service.get_full_graph(
        user_id=current_user.id,
        keyword=keyword,
        min_weight=min_weight,
        include_keywords=include_keywords,
    )


@router.get(
    "/api/photos/{photoId}/related",
    response_model=List[RelatedPhoto],
    summary="유사 사진 조회",
    description="특정 사진과 유사도 엣지로 연결된 사진 목록을 가중치 내림차순으로 조회한다.",
)
def get_related_photos(
    photoId: int = Path(..., gt=0, description="기준 사진 ID"),
    limit: int = Query(10, ge=1, le=50, description="조회할 최대 유사 사진 개수"),
    current_user: AuthUserOut = Depends(get_current_user),
) -> List[RelatedPhoto]:
    return graph_service.get_related_photos(photo_id=photoId, user_id=current_user.id, limit=limit)


@router.get(
    "/api/graph/keywords/{keywordId}",
    response_model=KeywordGraphOut,
    summary="키워드별 연관 그래프 조회",
    description="특정 키워드와 연결된 사진 목록 및 내부 유사도 엣지를 조회한다.",
)
def get_keyword_subgraph(
    keywordId: int = Path(..., gt=0, description="키워드 ID"),
    current_user: AuthUserOut = Depends(get_current_user),
) -> KeywordGraphOut:
    return graph_service.get_keyword_subgraph(keywordId, user_id=current_user.id)


@router.post(
    "/api/graph/edges",
    response_model=MessageResponse,
    summary="그래프 연결 가중치 저장/갱신",
    description="사진 간 유사도 연결 관계(edges)를 직접 저장 또는 갱신한다.",
)
def upsert_graph_edges(
    body: AIEdgesBatchRequest,
    current_user: AuthUserOut = Depends(get_current_user),
) -> MessageResponse:
    count = graph_service.upsert_edges_batch(body.edges, user_id=current_user.id, bidirectional=body.bidirectional)
    return MessageResponse(message=f"{count}건의 그래프 연결 관계가 저장되었습니다.")
