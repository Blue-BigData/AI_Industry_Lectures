"""
schemas/common.py – 공통 및 헬스 체크 응답 스키마
"""

from pydantic import BaseModel


class MessageResponse(BaseModel):
    message: str


class RootResponse(BaseModel):
    status: str
    project: str
    version: str


class HealthResponse(BaseModel):
    server: str
    database: str
    blob_storage: str
