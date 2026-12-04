"""
routers/health.py – 서버 상태 확인 및 데이터베이스 초기화 API
"""

from fastapi import APIRouter, HTTPException

from config import settings
from database import init_db, test_connection
from schemas.common import HealthResponse, MessageResponse, RootResponse
from services.storage_service import is_storage_configured

router = APIRouter(tags=["Health"])


@router.get("/", response_model=RootResponse, summary="루트 상태 확인")
def root() -> RootResponse:
    """서버 실행 상태를 확인한다."""
    return RootResponse(
        status="ok",
        project="Memory Graph",
        version=settings.APP_VERSION,
    )


@router.get("/health", response_model=HealthResponse, summary="헬스 체크")
def health_check() -> HealthResponse:
    """서버, Azure SQL Database 및 Azure Blob Storage 연결 상태를 확인한다."""
    db_ok = test_connection()
    blob_ok = is_storage_configured()
    return HealthResponse(
        server="ok",
        database="connected" if db_ok else "disconnected",
        blob_storage="configured" if blob_ok else "unconfigured",
    )


@router.post("/init-db", response_model=MessageResponse, summary="데이터베이스 테이블 초기화")
def initialize_database() -> MessageResponse:
    """schema.sql을 실행하여 8개 테이블 및 인덱스를 생성한다."""
    try:
        init_db()
        return MessageResponse(message="데이터베이스 초기화 완료")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"데이터베이스 초기화 실패: {exc}") from exc
