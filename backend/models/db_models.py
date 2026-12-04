"""
models/db_models.py – 데이터베이스 테이블 상수 및 도메인 엔티티 모델
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Optional


TABLE_USERS = "dbo.users"
TABLE_PHOTOS = "dbo.photos"
TABLE_KEYWORDS = "dbo.keywords"
TABLE_PHOTO_KEYWORDS = "dbo.photo_keywords"
TABLE_EDGES = "dbo.edges"
TABLE_EXHIBITIONS = "dbo.exhibitions"
TABLE_EXHIBITION_PHOTOS = "dbo.exhibition_photos"
TABLE_GUESTBOOK = "dbo.guestbook"


@dataclass(slots=True)
class UserModel:
    id: int
    nickname: str
    created_at: datetime


@dataclass(slots=True)
class PhotoModel:
    id: int
    blob_path: str
    thumb_path: Optional[str]
    blob_url: Optional[str]
    thumb_url: Optional[str]
    user_id: Optional[int]
    nickname: Optional[str]
    is_analyzed: bool
    created_at: datetime


@dataclass(slots=True)
class KeywordModel:
    id: int
    category: str
    name_ko: str
    prompts_en: Optional[str]
