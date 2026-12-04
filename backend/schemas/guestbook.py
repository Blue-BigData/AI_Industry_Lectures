"""
schemas/guestbook.py – 방명록 작성 및 조회 스키마 (프론트엔드 호환)
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field, model_validator


class GuestbookCreate(BaseModel):
    nickname: Optional[str] = Field(None, min_length=1, max_length=50, description="방문자 닉네임")
    author: Optional[str] = Field(None, min_length=1, max_length=50, description="방문자 닉네임 (프론트 호환)")
    text: Optional[str] = Field(None, min_length=1, max_length=500, description="방명록 내용")
    content: Optional[str] = Field(None, min_length=1, max_length=500, description="방명록 내용 (프론트 호환)")
    color: int = Field(default=0, ge=0, le=10, description="포스트잇 색상 인덱스")

    @model_validator(mode="after")
    def validate_fields(self) -> "GuestbookCreate":
        resolved_nick = (self.nickname or self.author or "").strip()
        resolved_text = (self.text or self.content or "").strip()
        if not resolved_nick:
            raise ValueError("닉네임(nickname 또는 author)은 공백만 입력할 수 없습니다.")
        if not resolved_text:
            raise ValueError("내용(text 또는 content)은 공백만 입력할 수 없습니다.")
        self.nickname = resolved_nick
        self.author = resolved_nick
        self.text = resolved_text
        self.content = resolved_text
        return self


class GuestbookOut(BaseModel):
    id: int
    exhibition_id: int
    nickname: str
    author: str = ""
    text: str
    content: str = ""
    color: int = 0
    created_at: datetime
    createdAt: Optional[datetime] = None

    @model_validator(mode="after")
    def sync_frontend_fields(self) -> "GuestbookOut":
        if not self.author:
            self.author = self.nickname
        if not self.content:
            self.content = self.text
        if self.createdAt is None:
            self.createdAt = self.created_at
        return self
