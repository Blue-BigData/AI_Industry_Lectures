"""
schemas/photo.py – 사진 및 키워드 관련 Pydantic 스키마
"""

from __future__ import annotations

from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, model_validator


class KeywordScore(BaseModel):
    keyword_id: int
    name_ko: str
    text: str = ""
    category: str
    score: float
    source: str

    @model_validator(mode="after")
    def sync_text(self) -> "KeywordScore":
        if not self.text:
            self.text = self.name_ko
        return self


class KeywordOut(BaseModel):
    id: int
    category: str
    name_ko: str
    prompts_en: Optional[str] = None


class PhotoCreate(BaseModel):
    """JSON 메타데이터 직접 등록용 스키마"""
    blob_path: str = Field(..., min_length=1, max_length=400, description="원본 이미지 경로")
    thumb_path: Optional[str] = Field(None, max_length=400, description="썸네일 경로")
    blob_url: Optional[str] = Field(None, max_length=1000, description="원본 이미지 URL")
    thumb_url: Optional[str] = Field(None, max_length=1000, description="썸네일 URL")
    nickname: Optional[str] = Field(None, max_length=50, description="업로더 닉네임")


class PhotoOut(BaseModel):
    id: int
    blob_path: str
    thumb_path: Optional[str] = None
    blob_url: Optional[str] = None
    thumb_url: Optional[str] = None
    url: Optional[str] = None
    moderation: str = "passed"
    nickname: Optional[str] = None
    is_analyzed: bool = False
    created_at: datetime

    @model_validator(mode="after")
    def sync_url(self) -> "PhotoOut":
        if not self.url:
            self.url = self.blob_url or self.thumb_url or self.blob_path
        return self


class PhotoDetail(PhotoOut):
    keywords: List[KeywordScore] = Field(default_factory=list)


class KeywordPatch(BaseModel):
    keyword_id: Optional[int] = Field(None, description="기존 키워드 ID")
    name_ko: Optional[str] = Field(None, min_length=1, max_length=50, description="키워드 한국어명")
    text: Optional[str] = Field(None, min_length=1, max_length=50, description="키워드 텍스트 (프론트 호환)")
    category: str = Field(default="general", min_length=1, max_length=50, description="키워드 분류")
    prompts_en: Optional[str] = Field(None, description="영문 프롬프트/설명")
    score: float = Field(default=1.0, ge=0.0, le=100.0, description="관련도 점수 (0.0~1.0 또는 0~100)")
    source: Literal["ai", "user"] = Field(default="user", description="키워드 출처")

    @model_validator(mode="after")
    def validate_identifier(self) -> "KeywordPatch":
        resolved_name = (self.name_ko or self.text or "").strip()
        if self.keyword_id is None and not resolved_name:
            raise ValueError("keyword_id 또는 name_ko(text) 중 하나는 반드시 입력해야 합니다.")
        if resolved_name:
            self.name_ko = resolved_name
            self.text = resolved_name
        self.category = self.category.strip() or "general"
        return self


class KeywordsPatchRequest(BaseModel):
    keywords: List[KeywordPatch] = Field(..., min_length=1, description="수정/추가할 키워드 목록")
    replace_user_keywords: bool = Field(
        default=False,
        description="True일 경우 기존 user 출처 키워드만 교체",
    )
    replace_all: Optional[bool] = Field(
        default=None,
        description="True일 경우 전달된 목록으로 사진 키워드 전체 동기화 (기본: text 기반 요청 시 자동 동기화)",
    )


class KeywordsPatchResponse(BaseModel):
    message: str
    photo_id: int
    keywords: List[KeywordScore]
