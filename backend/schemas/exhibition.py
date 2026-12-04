"""
schemas/exhibition.py – 전시장 생성/조회/수정 스키마 (최대 6장 제한 + 프론트엔드 호환)
"""

from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field, model_validator

from config import settings
from schemas.photo import PhotoOut


def _validate_photo_ids(photo_ids: List[int]) -> List[int]:
    if len(photo_ids) > settings.MAX_EXHIBITION_PHOTOS:
        raise ValueError(
            f"전시장에는 최대 {settings.MAX_EXHIBITION_PHOTOS}장의 사진만 등록할 수 있습니다."
        )
    if len(set(photo_ids)) != len(photo_ids):
        raise ValueError("전시장에 중복된 사진 ID를 등록할 수 없습니다.")
    for pid in photo_ids:
        if pid <= 0:
            raise ValueError("유효하지 않은 사진 ID가 포함되어 있습니다.")
    return photo_ids


class ExhibitionRoomItemInput(BaseModel):
    photoId: int = Field(..., gt=0)
    description: Optional[str] = Field(None, max_length=500)


class ExhibitionRoomInput(BaseModel):
    name: str = Field(default="전시실", max_length=100)
    items: List[ExhibitionRoomItemInput] = Field(default_factory=list)


class ExhibitionRoomItemOut(BaseModel):
    photoId: int
    url: Optional[str] = None
    description: Optional[str] = None


class ExhibitionRoomOut(BaseModel):
    id: int
    name: str = "전시실"
    items: List[ExhibitionRoomItemOut] = Field(default_factory=list)


class ExhibitionCreate(BaseModel):
    nickname: Optional[str] = Field(None, max_length=50, description="작성자 닉네임")
    keyword: Optional[str] = Field(None, max_length=50, description="전시장 주제 키워드")
    centerKeyword: Optional[str] = Field(None, max_length=50, description="전시장 중심 키워드 (프론트 호환)")
    keywords: Optional[List[str]] = Field(None, description="전시장 키워드 목록")
    title: str = Field(..., min_length=1, max_length=100, description="전시장 제목")
    description: Optional[str] = Field(None, max_length=1000, description="전시장 설명")
    photo_ids: List[int] = Field(
        default_factory=list,
        description="포함할 사진 ID 목록 (최대 6장)",
    )
    rooms: Optional[List[ExhibitionRoomInput]] = Field(
        None,
        description="프론트엔드 호환 전시실 구성 목록",
    )

    @model_validator(mode="after")
    def validate_and_normalize(self) -> "ExhibitionCreate":
        self.title = self.title.strip()
        if not self.title:
            raise ValueError("전시장 제목은 공백만 입력할 수 없습니다.")

        if self.nickname is not None:
            self.nickname = self.nickname.strip() or None

        if not self.keyword and self.centerKeyword:
            self.keyword = self.centerKeyword.strip() or None
        elif self.keyword:
            self.keyword = self.keyword.strip() or None

        if not self.centerKeyword and self.keyword:
            self.centerKeyword = self.keyword

        if self.rooms:
            extracted_ids = [item.photoId for room in self.rooms for item in room.items]
            if not self.photo_ids:
                self.photo_ids = extracted_ids

        _validate_photo_ids(self.photo_ids)
        return self


class ExhibitionOut(BaseModel):
    id: int
    nickname: str
    owner: str = ""
    keyword: Optional[str] = None
    centerKeyword: Optional[str] = None
    keywords: List[str] = Field(default_factory=list)
    title: str
    description: Optional[str] = None
    photo_count: int = 0
    photoCount: int = 0
    roomCount: int = 1
    cover_thumb_url: Optional[str] = None
    cover: Optional[str] = None
    created_at: datetime

    @model_validator(mode="after")
    def sync_frontend_fields(self) -> "ExhibitionOut":
        if not self.owner:
            self.owner = self.nickname
        if not self.centerKeyword and self.keyword:
            self.centerKeyword = self.keyword
        if not self.keywords and self.centerKeyword:
            self.keywords = [self.centerKeyword]
        if self.photoCount == 0 and self.photo_count > 0:
            self.photoCount = self.photo_count
        if not self.cover and self.cover_thumb_url:
            self.cover = self.cover_thumb_url
        return self


class ExhibitionDetail(ExhibitionOut):
    photos: List[PhotoOut] = Field(default_factory=list)
    rooms: List[ExhibitionRoomOut] = Field(default_factory=list)


class ExhibitionPatch(BaseModel):
    keyword: Optional[str] = Field(None, max_length=50)
    centerKeyword: Optional[str] = Field(None, max_length=50)
    keywords: Optional[List[str]] = None
    title: Optional[str] = Field(None, min_length=1, max_length=100)
    description: Optional[str] = Field(None, max_length=1000)
    photo_ids: Optional[List[int]] = Field(
        None,
        description="변경할 사진 ID 목록 (최대 6장)",
    )
    rooms: Optional[List[ExhibitionRoomInput]] = None

    @model_validator(mode="after")
    def validate_patch(self) -> "ExhibitionPatch":
        if self.title is not None:
            self.title = self.title.strip()
            if not self.title:
                raise ValueError("제목은 공백만 입력할 수 없습니다.")
        if not self.keyword and self.centerKeyword:
            self.keyword = self.centerKeyword.strip() or None
        if self.photo_ids is None and self.rooms is not None:
            self.photo_ids = [item.photoId for room in self.rooms for item in room.items]
        if self.photo_ids is not None:
            _validate_photo_ids(self.photo_ids)
        return self
