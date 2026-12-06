
"""
기본 사진 3장을 Azure Blob Storage에 업로드하고
업로드 경로를 manifest.json에 저장하는 스크립트
"""

import json
import mimetypes
from pathlib import Path

from services.storage_service import upload_photo_bytes_and_thumbnail


BASE_DIR = Path(__file__).resolve().parents[1]
PHOTO_DIR = BASE_DIR / "default_photos"

# 업로드 결과 저장 파일
MANIFEST_PATH = PHOTO_DIR / "manifest.json"

# 업로드할 기본 사진
DEFAULT_PHOTOS = [
    "sample_1.jpg",
    "sample_2.jpg",
    "sample_3.jpg",
]


def main():
    if MANIFEST_PATH.exists():
        print("이미 manifest.json이 존재합니다.")
        print("중복 업로드를 방지하기 위해 작업을 중단합니다.")
        print(f"파일 위치: {MANIFEST_PATH}")
        return

    uploaded_photos = []

    for filename in DEFAULT_PHOTOS:
        file_path = PHOTO_DIR / filename

        if not file_path.exists():
            raise FileNotFoundError(
                f"기본 사진을 찾을 수 없습니다: {file_path}"
            )

        image_bytes = file_path.read_bytes()

        content_type = mimetypes.guess_type(filename)[0]
        if not content_type:
            content_type = "image/jpeg"

        result = upload_photo_bytes_and_thumbnail(
            image_bytes=image_bytes,
            ext=file_path.suffix.lower(),
            orig_content_type=content_type,
        )

        uploaded_photos.append({
            "filename": filename,
            "blob_path": result.blob_path,
            "thumb_path": result.thumb_path,
            "blob_url": result.blob_url,
            "thumb_url": result.thumb_url,
        })

        print(f"[업로드 완료] {filename}")
        print(f"  blob_path: {result.blob_path}")
        print(f"  thumb_path: {result.thumb_path}")

    MANIFEST_PATH.write_text(
        json.dumps(uploaded_photos, ensure_ascii=False, indent=4),
        encoding="utf-8",
    )

    print("\n기본 사진 3장 업로드 완료!")
    print(f"업로드 정보 저장 위치: {MANIFEST_PATH}")


if __name__ == "__main__":
    main()
