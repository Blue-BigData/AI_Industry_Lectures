"""
services/storage_service.py – Azure Blob Storage 이미지 및 썸네일 관리
"""

from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Optional
import uuid

from azure.core.exceptions import ResourceExistsError, ResourceNotFoundError
from fastapi import HTTPException, UploadFile
import httpx
from PIL import Image, ImageOps, UnidentifiedImageError

from config import settings

from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

from azure.storage.blob import (
    BlobServiceClient,
    ContentSettings,
    BlobSasPermissions,
    generate_blob_sas,
)

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"}
ALLOWED_CONTENT_TYPES = {
    "image/jpeg",
    "image/jpg",
    "image/png",
    "image/webp",
    "image/gif",
    "image/bmp",
}


class StorageConfigError(RuntimeError):
    """Azure Blob Storage 설정 누락 오류"""


@dataclass(slots=True)
class UploadedBlobResult:
    blob_path: str
    thumb_path: str
    blob_url: str
    thumb_url: str


def is_storage_configured() -> bool:
    return bool(settings.azure_storage_connection_string)


def _get_blob_service_client() -> BlobServiceClient:
    conn_str = settings.azure_storage_connection_string
    if not conn_str:
        raise StorageConfigError(
            "AZURE_STORAGE_CONNECTION_STRING 환경 변수가 설정되지 않았습니다. "
            ".env 파일을 확인하세요."
        )
    return BlobServiceClient.from_connection_string(conn_str)


def _ensure_container(client: BlobServiceClient, container_name: str):
    container_client = client.get_container_client(container_name)
    try:
        container_client.create_container()
    except ResourceExistsError:
        pass
    return container_client


def _create_thumbnail_bytes(image_bytes: bytes) -> bytes:
    """원본 이미지 바이트로부터 EXIF 회전을 보정한 JPEG 썸네일을 생성한다."""
    try:
        with Image.open(BytesIO(image_bytes)) as img:
            img = ImageOps.exif_transpose(img)
            if img.mode not in ("RGB", "L"):
                img = img.convert("RGB")
            elif img.mode == "L":
                img = img.convert("RGB")
            img.thumbnail(settings.THUMBNAIL_MAX_SIZE, Image.Resampling.LANCZOS)
            out = BytesIO()
            img.save(out, format="JPEG", quality=85, optimize=True)
            return out.getvalue()
    except UnidentifiedImageError as exc:
        raise HTTPException(status_code=400, detail="유효한 이미지 파일이 아닙니다.") from exc


async def validate_and_read_upload(file: UploadFile) -> tuple[bytes, str, str, bytes]:
    """업로드 파일을 검증하고 (원본 바이트, 확장자, content_type, 썸네일 바이트)를 반환한다."""
    filename = file.filename or "image.jpg"
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        if file.content_type in ALLOWED_CONTENT_TYPES:
            ext = ".jpg" if "jpeg" in file.content_type else f".{file.content_type.split('/')[-1]}"
        else:
            raise HTTPException(
                status_code=400,
                detail="지원하지 않는 이미지 형식입니다. (jpg, jpeg, png, webp, gif, bmp만 허용)",
            )

    if file.content_type and file.content_type.lower() not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"지원하지 않는 Content-Type입니다: {file.content_type}",
        )

    image_bytes = await file.read()
    if not image_bytes:
        raise HTTPException(status_code=400, detail="빈 파일은 업로드할 수 없습니다.")
    if len(image_bytes) > settings.MAX_UPLOAD_SIZE_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"파일 크기는 최대 {settings.MAX_UPLOAD_SIZE_BYTES // (1024 * 1024)}MB를 초과할 수 없습니다.",
        )

    thumb_bytes = _create_thumbnail_bytes(image_bytes)
    orig_content_type = file.content_type or "image/jpeg"
    return image_bytes, ext, orig_content_type, thumb_bytes


def upload_photo_bytes_and_thumbnail(
    image_bytes: bytes,
    ext: str,
    orig_content_type: str,
    thumb_bytes: Optional[bytes] = None,
) -> UploadedBlobResult:
    """검증된 이미지 바이트와 썸네일을 Azure Blob Storage에 업로드한다."""
    if thumb_bytes is None:
        thumb_bytes = _create_thumbnail_bytes(image_bytes)

    try:
        service_client = _get_blob_service_client()
    except StorageConfigError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    container_name = settings.azure_storage_container_name
    container_client = _ensure_container(service_client, container_name)

    file_uuid = uuid.uuid4().hex
    blob_path = f"originals/{file_uuid}{ext}"
    thumb_path = f"thumbnails/{file_uuid}_thumb.jpg"

    orig_blob = container_client.get_blob_client(blob_path)
    thumb_blob = container_client.get_blob_client(thumb_path)

    orig_blob.upload_blob(
        image_bytes,
        overwrite=True,
        content_settings=ContentSettings(content_type=orig_content_type),
    )
    try:
        thumb_blob.upload_blob(
            thumb_bytes,
            overwrite=True,
            content_settings=ContentSettings(content_type="image/jpeg"),
        )
    except Exception:
        # 썸네일 업로드 실패 시 이미 올린 원본 롤백
        try:
            orig_blob.delete_blob()
        except Exception:
            pass
        raise

    return UploadedBlobResult(
        blob_path=blob_path,
        thumb_path=thumb_path,
        blob_url=orig_blob.url,
        thumb_url=thumb_blob.url,
    )


async def upload_photo_and_thumbnail(file: UploadFile) -> UploadedBlobResult:
    """업로드된 이미지와 생성된 썸네일을 Azure Blob Storage에 저장한다."""
    image_bytes, ext, orig_content_type, thumb_bytes = await validate_and_read_upload(file)
    return upload_photo_bytes_and_thumbnail(
        image_bytes=image_bytes,
        ext=ext,
        orig_content_type=orig_content_type,
        thumb_bytes=thumb_bytes,
    )


def download_photo_bytes(blob_path: str, blob_url: Optional[str] = None) -> bytes:
    """Azure Blob Storage 또는 URL에서 원본 이미지 바이트를 다운로드한다."""
    if blob_path.startswith("http://") or blob_path.startswith("https://"):
        resp = httpx.get(blob_path, timeout=30.0)
        resp.raise_for_status()
        return resp.content

    if is_storage_configured():
        service_client = _get_blob_service_client()
        container_client = service_client.get_container_client(settings.azure_storage_container_name)
        try:
            return container_client.get_blob_client(blob_path).download_blob().readall()
        except ResourceNotFoundError as exc:
            if blob_url:
                resp = httpx.get(blob_url, timeout=30.0)
                if resp.status_code == 200:
                    return resp.content
            raise HTTPException(status_code=404, detail="Blob Storage에서 이미지 파일을 찾을 수 없습니다.") from exc

    if blob_url:
        resp = httpx.get(blob_url, timeout=30.0)
        resp.raise_for_status()
        return resp.content

    raise HTTPException(
        status_code=503,
        detail="AZURE_STORAGE_CONNECTION_STRING이 설정되지 않아 이미지를 불러올 수 없습니다.",
    )


def delete_photo_blobs(blob_path: Optional[str], thumb_path: Optional[str]) -> None:
    """Azure Blob Storage에서 원본 및 썸네일 Blob을 삭제한다 (미설정 시 안전하게 건너뜀)."""
    if not is_storage_configured():
        return

    service_client = _get_blob_service_client()
    container_client = service_client.get_container_client(settings.azure_storage_container_name)

    for path in (blob_path, thumb_path):
        if not path:
            continue
        # URL 전체가 아닌 상대 blob 경로인 경우만 삭제 시도
        if path.startswith("http://") or path.startswith("https://"):
            continue
        try:
            container_client.get_blob_client(path).delete_blob()
        except ResourceNotFoundError:
            pass

def generate_photo_sas_url(blob_path: Optional[str]) -> Optional[str]:
    """비공개 Blob에 대한 읽기 전용 SAS URL을 생성한다."""
    if not blob_path:
        return None

    conn_str = settings.azure_storage_connection_string
    if not conn_str:
        return None

    # Azure Storage 연결 문자열에서 계정 정보 추출
    connection_values = {}
    for item in conn_str.split(";"):
        if "=" in item:
            key, value = item.split("=", 1)
            connection_values[key.strip().lower()] = value.strip()

    account_name = connection_values.get("accountname")
    account_key = connection_values.get("accountkey")

    if not account_name or not account_key:
        raise RuntimeError("Azure Storage 연결 문자열에 계정 정보가 없습니다.")

    container_name = settings.azure_storage_container_name

    blob_client = _get_blob_service_client().get_blob_client(
        container=container_name,
        blob=blob_path,
    )

    sas_token = generate_blob_sas(
        account_name=account_name,
        container_name=container_name,
        blob_name=blob_path,
        account_key=account_key,
        permission=BlobSasPermissions(read=True),
        expiry=datetime.now(timezone.utc) + timedelta(hours=1),
    )

    return f"{blob_client.url}?{sas_token}"


def get_photo_sas_urls(
    blob_path: Optional[str],
    thumb_path: Optional[str],
) -> tuple[Optional[str], Optional[str]]:
    """원본과 썸네일의 읽기 전용 SAS URL을 반환한다."""
    return (
        generate_photo_sas_url(blob_path),
        generate_photo_sas_url(thumb_path),
    )