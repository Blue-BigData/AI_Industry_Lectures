"""
services/photo_service.py – 사진 CRUD 및 키워드 연결 관리
"""

from __future__ import annotations

from typing import Dict, List, Optional

import pyodbc
from fastapi import HTTPException, UploadFile

from database import get_db
from schemas.photo import (
    KeywordPatch,
    KeywordScore,
    KeywordsPatchRequest,
    KeywordsPatchResponse,
    PhotoCreate,
    PhotoDetail,
    PhotoOut,
)
from services.graph_service import pack_vector
from services.storage_service import (
    delete_photo_blobs,
    upload_photo_bytes_and_thumbnail,
    validate_and_read_upload,
    get_photo_sas_urls,
)

def _attach_photo_sas_urls(photo: PhotoOut) -> PhotoOut:
    """사진 응답에 브라우저에서 접근 가능한 SAS URL을 적용한다."""
    blob_url, thumb_url = get_photo_sas_urls(
        photo.blob_path,
        photo.thumb_path,
    )

    return photo.model_copy(
        update={
            "blob_url": blob_url,
            "thumb_url": thumb_url,
            "url": blob_url or thumb_url,
        }
    )

def upsert_keyword(
    cursor: pyodbc.Cursor,
    name_ko: str,
    category: str = "general",
    prompts_en: Optional[str] = None,
    vector: Optional[List[float]] = None,
) -> int:
    """기존 키워드와 중복되지 않도록 조회 후 없으면 신규 생성한다."""
    clean_name = name_ko.strip()
    clean_cat = (category or "general").strip() or "general"
    vec_bytes = pack_vector(vector) if vector else None

    cursor.execute(
        "SELECT id, prompts_en, vector FROM dbo.keywords WHERE name_ko = ?",
        clean_name,
    )
    row = cursor.fetchone()
    if row:
        kw_id = int(row[0])
        existing_prompt = str(row[1]) if row[1] is not None else None
        should_update_prompt = prompts_en is not None and (
            existing_prompt is None
            or (existing_prompt.startswith("user:") and not prompts_en.startswith("user:"))
        )
        # 기존에 누락되거나 임시 user: 프리픽스인 보조 메타데이터 보완
        if should_update_prompt or (row[2] is None and vec_bytes is not None):
            cursor.execute(
                "UPDATE dbo.keywords "
                "SET prompts_en = CASE WHEN ? = 1 THEN ? ELSE prompts_en END, "
                "    vector = COALESCE(vector, ?) "
                "WHERE id = ?",
                1 if should_update_prompt else 0,
                prompts_en,
                vec_bytes,
                kw_id,
            )
        return kw_id

    try:
        cursor.execute(
            "INSERT INTO dbo.keywords (category, name_ko, prompts_en, vector) "
            "OUTPUT INSERTED.id "
            "VALUES (?, ?, ?, ?)",
            clean_cat,
            clean_name,
            prompts_en,
            vec_bytes,
        )
        inserted = cursor.fetchone()
        return int(inserted[0])
    except pyodbc.IntegrityError:
        cursor.execute("SELECT id FROM dbo.keywords WHERE name_ko = ?", clean_name)
        retry = cursor.fetchone()
        if not retry:
            raise
        return int(retry[0])


def _to_percent_score(score: float) -> float:
    val = float(score)
    return float(round(val * 100)) if val <= 1.0 else float(round(val))


def get_photo_keywords(
    cursor: pyodbc.Cursor,
    photo_id: int,
    as_percent: bool = False,
) -> List[KeywordScore]:
    """특정 사진에 연결된 키워드 목록을 점수 내림차순으로 조회한다."""
    cursor.execute(
        "SELECT k.id, k.name_ko, k.category, pk.score, pk.source "
        "FROM dbo.photo_keywords pk "
        "JOIN dbo.keywords k ON k.id = pk.keyword_id "
        "WHERE pk.photo_id = ? "
        "ORDER BY pk.score DESC, k.id ASC",
        photo_id,
    )
    return [
        KeywordScore(
            keyword_id=int(r[0]),
            name_ko=r[1],
            text=r[1],
            category=r[2],
            score=_to_percent_score(r[3]) if as_percent else float(r[3]),
            source=r[4],
        )
        for r in cursor.fetchall()
    ]


async def create_photo_from_upload(
    file: UploadFile,
    user_id: int,
    nickname: Optional[str] = None,
    keywords: Optional[str] = None,
    auto_analyze: bool = True,
) -> PhotoDetail:
    """
    이미지를 검증한 뒤(AI 서비스 연동 시 유해성 검사 및 분석 선행),
    Azure Blob Storage에 원본/썸네일을 업로드하고 DB에 저장한다.
    """
    from services.ai_service import (
        call_ai_upload,
        is_ai_configured,
        save_remote_keywords_to_db,
        sync_photo_edges_via_ai,
    )

    image_bytes, ext, content_type, thumb_bytes = await validate_and_read_upload(file)
    clean_nick = nickname.strip() if nickname and nickname.strip() else None
    clean_kw = keywords.strip() if keywords and keywords.strip() else ""

    ai_result = None
    emb_bytes: Optional[bytes] = None
    if auto_analyze and is_ai_configured():
        filename = file.filename or f"upload{ext}"
        ai_result = call_ai_upload(
            file_bytes=image_bytes,
            filename=filename,
            content_type=content_type,
            keywords=clean_kw,
        )
        embedding = ai_result.get("embedding") or []
        if embedding:
            emb_bytes = pack_vector(embedding)

    uploaded = upload_photo_bytes_and_thumbnail(
        image_bytes=image_bytes,
        ext=ext,
        orig_content_type=content_type,
        thumb_bytes=thumb_bytes,
    )

    photo_id: int
    try:
        with get_db(commit=True) as cursor:
            # 인증된 계정 ID를 소유자로 저장한다. 닉네임으로 계정을 추정하지 않는다.
            is_analyzed = 1 if ai_result is not None else 0
            cursor.execute(
                "INSERT INTO dbo.photos "
                "(user_id, nickname, blob_path, thumb_path, blob_url, thumb_url, embedding, is_analyzed) "
                "OUTPUT INSERTED.id, INSERTED.blob_path, INSERTED.thumb_path, "
                "       INSERTED.blob_url, INSERTED.thumb_url, INSERTED.nickname, "
                "       INSERTED.is_analyzed, INSERTED.created_at "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                user_id,
                clean_nick,
                uploaded.blob_path,
                uploaded.thumb_path,
                uploaded.blob_url,
                uploaded.thumb_url,
                emb_bytes,
                is_analyzed,
            )
            row = cursor.fetchone()
            photo_id = int(row[0])

            saved_keywords: List[KeywordScore] = []
            if ai_result is not None:
                raw_saved = save_remote_keywords_to_db(
                    cursor=cursor,
                    photo_id=photo_id,
                    raw_keywords=ai_result.get("keywords", []),
                    replace_all=False,
                    replace_ai_only=True,
                )
                saved_keywords = [
                    kw.model_copy(update={"score": _to_percent_score(kw.score)})
                    for kw in raw_saved
                ]

            result = PhotoDetail(
                id=photo_id,
                blob_path=row[1],
                thumb_path=row[2],
                blob_url=row[3],
                thumb_url=row[4],
                nickname=row[5],
                is_analyzed=bool(row[6]),
                created_at=row[7],
                keywords=saved_keywords,
            )
    except Exception:
        # DB 저장 실패 시 Blob Storage에 올라간 파일 정리
        try:
            delete_photo_blobs(uploaded.blob_path, uploaded.thumb_path)
        except Exception:
            pass
        raise

    if ai_result is not None and emb_bytes is not None:
        try:
            sync_photo_edges_via_ai(photo_id=photo_id, user_id=user_id)
        except Exception as exc:
            # 엣지 계산 실패가 사진 업로드 자체를 롤백하지 않도록 경고 로그만 기록
            print(f"업로드 후 AI 엣지 동기화 경고 (photo_id={photo_id}): {exc}")

    return _attach_photo_sas_urls(result)


def register_photo_metadata(body: PhotoCreate, user_id: int) -> PhotoOut:
    """이미 저장된 Blob 경로 메타데이터로 사진 레코드를 등록한다."""
    clean_nick = body.nickname.strip() if body.nickname and body.nickname.strip() else None
    with get_db(commit=True) as cursor:
        cursor.execute(
            "INSERT INTO dbo.photos (user_id, nickname, blob_path, thumb_path, blob_url, thumb_url) "
            "OUTPUT INSERTED.id, INSERTED.blob_path, INSERTED.thumb_path, "
            "       INSERTED.blob_url, INSERTED.thumb_url, INSERTED.nickname, "
            "       INSERTED.is_analyzed, INSERTED.created_at "
            "VALUES (?, ?, ?, ?, ?, ?)",
            user_id,
            clean_nick,
            body.blob_path,
            body.thumb_path,
            body.blob_url,
            body.thumb_url,
        )
        row = cursor.fetchone()
        result = PhotoOut(
        id=int(row[0]),
        blob_path=row[1],
        thumb_path=row[2],
        blob_url=row[3],
        thumb_url=row[4],
        nickname=row[5],
        is_analyzed=bool(row[6]),
        created_at=row[7],
    )

    return _attach_photo_sas_urls(result)


def list_photos(
    user_id: int,
    skip: int = 0,
    limit: int = 100,
    keyword: Optional[str] = None,
    nickname: Optional[str] = None,
) -> List[PhotoDetail]:
    """사진 목록을 키워드 정보와 함께 조회한다."""
    with get_db(commit=False) as cursor:
        conditions: List[str] = ["p.user_id = ?"]
        params: List[object] = [user_id]

        joins = ""
        if keyword and keyword.strip():
            joins = (
                "JOIN dbo.photo_keywords pkf ON pkf.photo_id = p.id "
                "JOIN dbo.keywords kf ON kf.id = pkf.keyword_id "
            )
            conditions.append("kf.name_ko = ?")
            params.append(keyword.strip())

        if nickname and nickname.strip():
            conditions.append("p.nickname = ?")
            params.append(nickname.strip())

        where_clause = f"WHERE {' AND '.join(conditions)} " if conditions else ""
        sql = (
            f"SELECT DISTINCT p.id, p.blob_path, p.thumb_path, p.blob_url, p.thumb_url, "
            f"p.nickname, p.is_analyzed, p.created_at "
            f"FROM dbo.photos p {joins}{where_clause}"
            f"ORDER BY p.created_at DESC, p.id DESC "
            f"OFFSET ? ROWS FETCH NEXT ? ROWS ONLY"
        )
        params.extend([skip, limit])
        cursor.execute(sql, *params)
        rows = cursor.fetchall()

        if not rows:
            return []

        photo_ids = [int(r[0]) for r in rows]
        placeholders = ",".join("?" for _ in photo_ids)
        cursor.execute(
            f"SELECT pk.photo_id, k.id, k.name_ko, k.category, pk.score, pk.source "
            f"FROM dbo.photo_keywords pk "
            f"JOIN dbo.keywords k ON k.id = pk.keyword_id "
            f"WHERE pk.photo_id IN ({placeholders}) "
            f"ORDER BY pk.score DESC, k.id ASC",
            *photo_ids,
        )
        kw_map: Dict[int, List[KeywordScore]] = {pid: [] for pid in photo_ids}
        for pid, kid, name_ko, category, score, source in cursor.fetchall():
            kw_map[int(pid)].append(
                KeywordScore(
                    keyword_id=int(kid),
                    name_ko=name_ko,
                    text=name_ko,
                    category=category,
                    score=_to_percent_score(score),
                    source=source,
                )
            )

        results = [
            PhotoDetail(
                id=int(r[0]),
                blob_path=r[1],
                thumb_path=r[2],
                blob_url=r[3],
                thumb_url=r[4],
                nickname=r[5],
                is_analyzed=bool(r[6]),
                created_at=r[7],
                keywords=kw_map.get(int(r[0]), []),
            )
            for r in rows
        ]

        return [_attach_photo_sas_urls(photo) for photo in results]


def get_photo_detail(photo_id: int, user_id: int) -> PhotoDetail:
    """사진 상세 정보와 연결된 키워드 목록을 조회한다."""
    with get_db(commit=False) as cursor:
        cursor.execute(
            "SELECT id, blob_path, thumb_path, blob_url, thumb_url, nickname, is_analyzed, created_at "
            "FROM dbo.photos WHERE id = ? AND user_id = ?",
            photo_id,
            user_id,
        )
        row = cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="사진을 찾을 수 없습니다.")

        keywords = get_photo_keywords(cursor, photo_id, as_percent=True)
        result = PhotoDetail(
            id=int(row[0]),
            blob_path=row[1],
            thumb_path=row[2],
            blob_url=row[3],
            thumb_url=row[4],
            nickname=row[5],
            is_analyzed=bool(row[6]),
            created_at=row[7],
            keywords=keywords,
        )

        return _attach_photo_sas_urls(result)



def delete_photo(photo_id: int, user_id: int) -> None:
    """사진과 관련 데이터를 삭제한다. 샘플 사진의 공용 Blob은 유지한다."""
    blob_path: Optional[str] = None
    thumb_path: Optional[str] = None
    is_sample = False

    with get_db(commit=True) as cursor:
        cursor.execute(
            """
            SELECT blob_path, thumb_path, is_sample
            FROM dbo.photos
            WHERE id = ? AND user_id = ?
            """,
            photo_id,
            user_id,
        )
        row = cursor.fetchone()

        if not row:
            raise HTTPException(
                status_code=404,
                detail="사진을 찾을 수 없습니다.",
            )

        blob_path = row[0]
        thumb_path = row[1]
        is_sample = bool(row[2])

        # 사진을 참조하는 관계 데이터 정리
        cursor.execute(
            "DELETE FROM dbo.edges WHERE src_id = ? OR dst_id = ?",
            photo_id,
            photo_id,
        )

        cursor.execute(
            "DELETE FROM dbo.photo_keywords WHERE photo_id = ?",
            photo_id,
        )

        cursor.execute(
            "DELETE FROM dbo.exhibition_photos WHERE photo_id = ?",
            photo_id,
        )

        # DB 사진 레코드 삭제
        cursor.execute(
            "DELETE FROM dbo.photos WHERE id = ? AND user_id = ?",
            photo_id,
            user_id,
        )

    # 샘플 사진은 다른 사용자도 같은 Blob을 공유하므로 실제 파일은 삭제하지 않는다.
    if not is_sample:
        try:
            delete_photo_blobs(blob_path, thumb_path)
        except Exception as exc:
            print(f"Blob 삭제 중 경고 (photo_id={photo_id}): {exc}")


def patch_photo_keywords(
    photo_id: int,
    body: KeywordsPatchRequest,
    user_id: int,
) -> KeywordsPatchResponse:
    """사진에 연결된 키워드를 수정하거나 사용자 키워드를 추가한다."""
    with get_db(commit=True) as cursor:
        cursor.execute("SELECT id FROM dbo.photos WHERE id = ? AND user_id = ?", photo_id, user_id)
        if not cursor.fetchone():
            raise HTTPException(status_code=404, detail="사진을 찾을 수 없습니다.")

        should_replace_all = (
            body.replace_all
            if body.replace_all is not None
            else (not body.replace_user_keywords and any(kw.text is not None for kw in body.keywords))
        )
        if should_replace_all:
            cursor.execute("DELETE FROM dbo.photo_keywords WHERE photo_id = ?", photo_id)
        elif body.replace_user_keywords:
            cursor.execute(
                "DELETE FROM dbo.photo_keywords WHERE photo_id = ? AND source = 'user'",
                photo_id,
            )

        for kw in body.keywords:
            target_keyword_id: Optional[int] = kw.keyword_id
            if target_keyword_id is not None:
                cursor.execute(
                    "SELECT id FROM dbo.keywords WHERE id = ?",
                    target_keyword_id,
                )
                if not cursor.fetchone():
                    raise HTTPException(
                        status_code=404,
                        detail=f"존재하지 않는 키워드 ID입니다: {target_keyword_id}",
                    )
            else:
                assert kw.name_ko is not None
                target_keyword_id = upsert_keyword(
                    cursor=cursor,
                    name_ko=kw.name_ko,
                    category=kw.category,
                    prompts_en=kw.prompts_en,
                )

            normalized_score = float(kw.score) / 100.0 if kw.score > 1.0 else float(kw.score)

            cursor.execute(
                "MERGE dbo.photo_keywords AS target "
                "USING (SELECT ? AS photo_id, ? AS keyword_id) AS src "
                "ON target.photo_id = src.photo_id AND target.keyword_id = src.keyword_id "
                "WHEN MATCHED THEN UPDATE SET score = ?, source = ? "
                "WHEN NOT MATCHED THEN INSERT (photo_id, keyword_id, score, source) "
                "VALUES (?, ?, ?, ?);",
                photo_id,
                target_keyword_id,
                normalized_score,
                kw.source,
                photo_id,
                target_keyword_id,
                normalized_score,
                kw.source,
            )

        updated_keywords = get_photo_keywords(cursor, photo_id, as_percent=True)
        return KeywordsPatchResponse(
            message="키워드 수정 완료",
            photo_id=photo_id,
            keywords=updated_keywords,
        )


def delete_photo_keyword(photo_id: int, keyword_id: int, user_id: int) -> None:
    """사진에서 특정 키워드 연결을 제거한다."""
    with get_db(commit=True) as cursor:
        cursor.execute(
            "DELETE FROM dbo.photo_keywords "
            "WHERE photo_id = ? AND keyword_id = ? "
            "AND EXISTS (SELECT 1 FROM dbo.photos p WHERE p.id = dbo.photo_keywords.photo_id AND p.user_id = ?)",
            photo_id,
            keyword_id,
            user_id,
        )
        if cursor.rowcount == 0:
            raise HTTPException(
                status_code=404,
                detail="해당 사진에 연결된 키워드를 찾을 수 없습니다.",
            )
