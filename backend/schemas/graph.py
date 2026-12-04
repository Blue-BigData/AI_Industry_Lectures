"""
schemas/graph.py – 그래프 데이터 조회 및 엣지 관리 스키마
"""

from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field

from schemas.photo import KeywordScore


class GraphNode(BaseModel):
    id: int
    blob_path: str
    thumb_path: Optional[str] = None
    blob_url: Optional[str] = None
    thumb_url: Optional[str] = None
    nickname: Optional[str] = None
    created_at: Optional[datetime] = None
    keywords: List[KeywordScore] = Field(default_factory=list)


class KeywordNode(BaseModel):
    id: int
    name_ko: str
    category: str
    photo_count: int = 0


class PhotoKeywordEdge(BaseModel):
    photo_id: int
    keyword_id: int
    score: float
    source: str


class GraphEdge(BaseModel):
    src_id: int
    dst_id: int
    weight: float


class GraphOut(BaseModel):
    nodes: List[GraphNode] = Field(default_factory=list)
    edges: List[GraphEdge] = Field(default_factory=list)
    keyword_nodes: List[KeywordNode] = Field(default_factory=list)
    photo_keyword_edges: List[PhotoKeywordEdge] = Field(default_factory=list)


class RelatedPhoto(BaseModel):
    id: int
    blob_path: str
    thumb_path: Optional[str] = None
    blob_url: Optional[str] = None
    thumb_url: Optional[str] = None
    weight: float


class KeywordGraphOut(BaseModel):
    keyword: KeywordNode
    photos: List[GraphNode] = Field(default_factory=list)
    edges: List[GraphEdge] = Field(default_factory=list)
