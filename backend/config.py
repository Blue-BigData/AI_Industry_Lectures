"""
config.py – 애플리케이션 환경변수 및 설정 관리
"""

from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(dotenv_path=BASE_DIR / ".env")


class Settings:
    """환경변수 기반 애플리케이션 설정"""

    APP_TITLE: str = "Memory Graph API"
    APP_VERSION: str = "1.0.0"
    APP_DESCRIPTION: str = (
        "Memory Graph 서비스 백엔드 API – 사진 업로드, AI 분석 결과 연동, "
        "의미 그래프 조회, 전시장 및 방명록 관리"
    )

    @property
    def sql_connection_string(self) -> str:
        return os.getenv("SQL_CONNECTION_STRING", "").strip()

    @property
    def azure_storage_connection_string(self) -> str:
        return os.getenv("AZURE_STORAGE_CONNECTION_STRING", "").strip()

    @property
    def azure_storage_container_name(self) -> str:
        return os.getenv("AZURE_STORAGE_CONTAINER_NAME", "memorygraph-photos").strip() or "memorygraph-photos"

    @property
    def cors_origins(self) -> list[str]:
        raw = os.getenv("CORS_ORIGINS", "*").strip()
        if not raw or raw == "*":
            return ["*"]
        return [origin.strip() for origin in raw.split(",") if origin.strip()]

    @property
    def ai_service_url(self) -> str:
        return os.getenv("AI_SERVICE_URL", "").strip().rstrip("/")

    @property
    def ai_service_key(self) -> str:
        return os.getenv("AI_SERVICE_KEY", "").strip()

    AI_REQUEST_TIMEOUT_SECONDS: float = 60.0
    MAX_EXHIBITION_PHOTOS: int = 6
    MAX_UPLOAD_SIZE_BYTES: int = 20 * 1024 * 1024  # 20 MB
    THUMBNAIL_MAX_SIZE: tuple[int, int] = (400, 400)


settings = Settings()
