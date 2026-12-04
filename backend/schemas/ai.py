"""
schemas/ai.py – AI 분석 결과 수신 및 외부 AI 서비스 연동 스키마
"""

from __future__ import annotations

from typing import Dict, List, Optional

from pydantic import BaseModel, Field, field_validator

from schemas.photo import KeywordScore


class AIKeywordInput(BaseModel):
    name_ko: str = Field(..., min_length=1, max_length=50, description="추출된 한국어 키워드")
    category: str = Field(default="general", min_length=1, max_length=50, description="키워드 카테고리")
    prompts_en: Optional[str] = Field(None, description="영문 설명/프롬프트")
    score: float = Field(..., ge=0.0, le=1.0, description="신뢰도/관련도 점수")
    vector: Optional[List[float]] = Field(None, description="키워드 임베딩 벡터")

    @field_validator("name_ko", "category")
    @classmethod
    def strip_non_empty(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("공백만 입력할 수 없습니다.")
        return cleaned


class AIAnalysisRequest(BaseModel):
    photo_id: int = Field(..., gt=0, description="분석 대상 사진 ID")
    embedding: Optional[List[float]] = Field(None, description="이미지 임베딩 벡터")
    keywords: List[AIKeywordInput] = Field(default_factory=list, description="AI가 추출한 키워드 목록")
    replace_ai_keywords: bool = Field(
        default=True,
        description="True이면 기존 ai 키워드를 새 결과로 교체 (user 키워드는 유지)",
    )
    recompute_edges: bool = Field(
        default=True,
        description="임베딩이 전달된 경우 다른 사진들과 코사인 유사도를 계산해 edges 갱신",
    )
    similarity_threshold: float = Field(
        default=0.5, ge=0.0, le=1.0, description="유사도 엣지 생성 최소 임계값"
    )
    top_k: int = Field(default=10, ge=1, le=50, description="사진당 최대 연결 수")


class AIAnalysisResponse(BaseModel):
    message: str
    photo_id: int
    embedding_saved: bool
    saved_keywords: List[KeywordScore]
    edges_updated: int = 0


class EdgeInput(BaseModel):
    src_id: int = Field(..., gt=0)
    dst_id: int = Field(..., gt=0)
    weight: float = Field(..., ge=0.0, le=1.0)


class AIEdgesBatchRequest(BaseModel):
    edges: List[EdgeInput] = Field(..., min_length=1)
    bidirectional: bool = Field(default=True, description="양방향(src<->dst) 엣지 동시 저장 여부")


# ──────────────────────────────────────────────
# 배포된 외부 AI API 연동용 스키마
# ──────────────────────────────────────────────

class RemoteAIHealthResponse(BaseModel):
    status: str
    model: Optional[str] = None
    loaded: Optional[bool] = None


class AISafetyResult(BaseModel):
    Hate: int = 0
    SelfHarm: int = 0
    Sexual: int = 0
    Violence: int = 0
    max_severity: int = 0
    status: str
    allowed: bool


class AIKeywordSuggestion(BaseModel):
    label: str
    ko: str
    sim: float
    exact: bool = False


class AIKeywordsResolveResponse(BaseModel):
    input: str
    keyword: str
    label: str
    ko: str
    kind: str
    suggestions: List[AIKeywordSuggestion] = Field(default_factory=list)


class RemoteAIAnalyzeResponse(BaseModel):
    message: str
    photo_id: int
    safety: Optional[AISafetyResult] = None
    embedding_dim: int = 0
    saved_keywords: List[KeywordScore] = Field(default_factory=list)
    suggestions: Dict[str, List[AIKeywordSuggestion]] = Field(default_factory=dict)
    edges_updated: int = 0
    seconds: Optional[float] = None


class AIKeywordsApplyRequest(BaseModel):
    add: List[str] = Field(default_factory=list, description="사용자가 직접 추가할 키워드 단어 목록")
    accept: List[str] = Field(default_factory=list, description="추천 목록에서 수락한 영문 label 목록")
    remove: List[str] = Field(default_factory=list, description="제거할 키워드 영문 label 또는 한국어명 목록")
    recompute_edges: bool = Field(default=True, description="키워드 변경 후 사진 연결 관계 재계산 여부")


class AIKeywordsApplyResponse(BaseModel):
    message: str
    photo_id: int
    saved_keywords: List[KeywordScore]
    edges_updated: int = 0


class AIEdgeDetail(BaseModel):
    source: int
    target: int
    type: str
    weight: float
    shared: List[str] = Field(default_factory=list)


class AIEdgesSyncResponse(BaseModel):
    message: str
    target_id: int
    edges_updated: int
    edges: List[AIEdgeDetail] = Field(default_factory=list)


class AIGraphRecomputeRequest(BaseModel):
    nickname: Optional[str] = Field(None, max_length=50, description="특정 사용자 사진만 재계산할 경우 닉네임 지정")


class AIGraphRecomputeResponse(BaseModel):
    message: str
    photos_count: int
    edges_updated: int
    keyword_edges: int = 0


class AIRecommendRequest(BaseModel):
    label: str = Field(..., min_length=1, description="추천 기준 키워드 label 또는 한국어명 (예: 'dog', 'user:초코', '바다')")
    top_n: int = Field(default=6, ge=1, le=20, description="추천할 최대 사진 수")
    nickname: Optional[str] = Field(None, max_length=50, description="특정 사용자 사진 범위로 제한할 경우 지정")


class AIRecommendedPhoto(BaseModel):
    id: int
    blob_path: str
    thumb_path: Optional[str] = None
    blob_url: Optional[str] = None
    thumb_url: Optional[str] = None
    score: float


class AIRecommendResponse(BaseModel):
    label: str
    photos: List[AIRecommendedPhoto] = Field(default_factory=list)
