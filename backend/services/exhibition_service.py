"""
services/exhibition_service.py – 전시장 CRUD, 최대 6장 제한 검증 및 프론트엔드 호환
"""

from __future__ import annotations

import json
from typing import List, Optional, Tuple

import pyodbc
from fastapi import HTTPException

from config import settings
from database import ensure_user, get_db
from schemas.exhibition import (
    ExhibitionCreate,
    ExhibitionDetail,
    ExhibitionOut,
    ExhibitionPatch,
    ExhibitionRoomItemOut,
    ExhibitionRoomOut,
)
from schemas.photo import PhotoOut


def _validate_and_check_photos(cursor: pyodbc.Cursor, photo_ids: List[int]) -> None:
    """전시장 사진 최대 개수(6장) 및 DB 존재 여부를 검증한다."""
    if len(photo_ids) > settings.MAX_EXHIBITION_PHOTOS:
        raise HTTPException(
            status_code=400,
            detail=f"전시장에는 최대 {settings.MAX_EXHIBITION_PHOTOS}장의 사진만 등록할 수 있습니다.",
        )
    if not photo_ids:
        return

    placeholders = ",".join("?" for _ in photo_ids)
    cursor.execute(
        f"SELECT id FROM dbo.photos WHERE id IN ({placeholders})",
        *photo_ids,
    )
    existing = {int(r[0]) for r in cursor.fetchall()}
    missing = [pid for pid in photo_ids if pid not in existing]
    if missing:
        raise HTTPException(
            status_code=404,
            detail=f"존재하지 않는 사진 ID가 포함되어 있습니다: {missing}",
        )


def _parse_keywords_json(raw_json: Optional[str], fallback_keyword: Optional[str]) -> List[str]:
    if raw_json:
        try:
            parsed = json.loads(raw_json)
            if isinstance(parsed, list):
                return [str(k) for k in parsed if str(k).strip()]
        except Exception:
            pass
    return [fallback_keyword] if fallback_keyword else []


def _fetch_exhibition_photos_and_items(
    cursor: pyodbc.Cursor,
    exhibition_id: int,
) -> Tuple[List[PhotoOut], List[ExhibitionRoomItemOut]]:
    cursor.execute(
        "SELECT p.id, p.blob_path, p.thumb_path, p.blob_url, p.thumb_url, "
        "       p.nickname, p.is_analyzed, p.created_at, ep.description "
        "FROM dbo.exhibition_photos ep "
        "JOIN dbo.photos p ON p.id = ep.photo_id "
        "WHERE ep.exhibition_id = ? "
        "ORDER BY ep.sort_order ASC",
        exhibition_id,
    )
    photos: List[PhotoOut] = []
    room_items: List[ExhibitionRoomItemOut] = []
    for p in cursor.fetchall():
        photo_obj = PhotoOut(
            id=int(p[0]),
            blob_path=p[1],
            thumb_path=p[2],
            blob_url=p[3],
            thumb_url=p[4],
            nickname=p[5],
            is_analyzed=bool(p[6]),
            created_at=p[7],
        )
        photos.append(photo_obj)
        room_items.append(
            ExhibitionRoomItemOut(
                photoId=photo_obj.id,
                url=photo_obj.url,
                description=p[8],
            )
        )
    return photos, room_items


def create_exhibition(
    body: ExhibitionCreate,
    default_nickname: Optional[str] = None,
) -> ExhibitionDetail:
    """새 전시장을 생성하고 최대 6장의 사진을 연결한다."""
    effective_nick = (body.nickname or default_nickname or "나").strip() or "나"
    clean_kw = body.keyword.strip() if body.keyword and body.keyword.strip() else None
    kw_list = [k.strip() for k in (body.keywords or []) if k.strip()] or (
        [clean_kw] if clean_kw else []
    )
    keywords_json = json.dumps(kw_list, ensure_ascii=False) if kw_list else None

    item_pairs: List[Tuple[int, Optional[str]]] = []
    if body.rooms:
        for room in body.rooms:
            for item in room.items:
                item_pairs.append((item.photoId, item.description))
    else:
        item_pairs = [(pid, None) for pid in body.photo_ids]

    photo_ids = [pid for pid, _ in item_pairs]

    with get_db(commit=True) as cursor:
        _validate_and_check_photos(cursor, photo_ids)
        user_id = ensure_user(cursor, effective_nick)

        cursor.execute(
            "INSERT INTO dbo.exhibitions (user_id, nickname, keyword, keywords_json, title, description) "
            "OUTPUT INSERTED.id, INSERTED.nickname, INSERTED.keyword, INSERTED.keywords_json, "
            "       INSERTED.title, INSERTED.description, INSERTED.created_at "
            "VALUES (?, ?, ?, ?, ?, ?)",
            user_id,
            effective_nick,
            clean_kw,
            keywords_json,
            body.title,
            body.description,
        )
        row = cursor.fetchone()
        exhibition_id = int(row[0])

        for idx, (pid, item_desc) in enumerate(item_pairs):
            cursor.execute(
                "INSERT INTO dbo.exhibition_photos (exhibition_id, photo_id, sort_order, description) "
                "VALUES (?, ?, ?, ?)",
                exhibition_id,
                pid,
                idx,
                item_desc,
            )

        photos, room_items = _fetch_exhibition_photos_and_items(cursor, exhibition_id)
        cover_thumb = (
            photos[0].thumb_url or photos[0].blob_url or photos[0].thumb_path or photos[0].blob_path
            if photos
            else None
        )
        room_name = body.rooms[0].name if body.rooms and body.rooms[0].name else "전시실"
        return ExhibitionDetail(
            id=exhibition_id,
            nickname=row[1],
            keyword=row[2],
            keywords=_parse_keywords_json(row[3], row[2]),
            title=row[4],
            description=row[5],
            photo_count=len(photos),
            photoCount=len(photos),
            roomCount=1,
            cover_thumb_url=cover_thumb,
            cover=cover_thumb,
            created_at=row[6],
            photos=photos,
            rooms=[ExhibitionRoomOut(id=exhibition_id, name=room_name, items=room_items)],
        )


def list_exhibitions(
    skip: int = 0,
    limit: int = 20,
    keyword: Optional[str] = None,
    nickname: Optional[str] = None,
) -> List[ExhibitionOut]:
    """전시장 목록을 조회한다."""
    with get_db(commit=False) as cursor:
        conditions: List[str] = []
        params: List[object] = []

        if keyword and keyword.strip():
            conditions.append("e.keyword = ?")
            params.append(keyword.strip())
        if nickname and nickname.strip():
            conditions.append("e.nickname = ?")
            params.append(nickname.strip())

        where_clause = f"WHERE {' AND '.join(conditions)} " if conditions else ""
        sql = (
            f"SELECT e.id, e.nickname, e.keyword, e.keywords_json, e.title, e.description, e.created_at, "
            f"       COUNT(ep.photo_id) AS photo_count, "
            f"       (SELECT TOP 1 COALESCE(p.thumb_url, p.blob_url, p.thumb_path, p.blob_path) "
            f"        FROM dbo.exhibition_photos ep2 "
            f"        JOIN dbo.photos p ON p.id = ep2.photo_id "
            f"        WHERE ep2.exhibition_id = e.id "
            f"        ORDER BY ep2.sort_order ASC) AS cover_thumb_url "
            f"FROM dbo.exhibitions e "
            f"LEFT JOIN dbo.exhibition_photos ep ON ep.exhibition_id = e.id "
            f"{where_clause}"
            f"GROUP BY e.id, e.nickname, e.keyword, e.keywords_json, e.title, e.description, e.created_at "
            f"ORDER BY e.created_at DESC, e.id DESC "
            f"OFFSET ? ROWS FETCH NEXT ? ROWS ONLY"
        )
        params.extend([skip, limit])
        cursor.execute(sql, *params)
        return [
            ExhibitionOut(
                id=int(r[0]),
                nickname=r[1],
                keyword=r[2],
                keywords=_parse_keywords_json(r[3], r[2]),
                title=r[4],
                description=r[5],
                created_at=r[6],
                photo_count=int(r[7]),
                photoCount=int(r[7]),
                roomCount=1,
                cover_thumb_url=r[8],
                cover=r[8],
            )
            for r in cursor.fetchall()
        ]


def get_exhibition(exhibition_id: int) -> ExhibitionDetail:
    """전시장 상세 정보 및 포함된 사진 목록을 조회한다."""
    with get_db(commit=False) as cursor:
        cursor.execute(
            "SELECT id, nickname, keyword, keywords_json, title, description, created_at "
            "FROM dbo.exhibitions WHERE id = ?",
            exhibition_id,
        )
        row = cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="전시장을 찾을 수 없습니다.")

        photos, room_items = _fetch_exhibition_photos_and_items(cursor, exhibition_id)
        cover_thumb = (
            photos[0].thumb_url or photos[0].blob_url or photos[0].thumb_path or photos[0].blob_path
            if photos
            else None
        )
        return ExhibitionDetail(
            id=int(row[0]),
            nickname=row[1],
            keyword=row[2],
            keywords=_parse_keywords_json(row[3], row[2]),
            title=row[4],
            description=row[5],
            photo_count=len(photos),
            photoCount=len(photos),
            roomCount=1,
            cover_thumb_url=cover_thumb,
            cover=cover_thumb,
            created_at=row[6],
            photos=photos,
            rooms=[ExhibitionRoomOut(id=int(row[0]), name="전시실", items=room_items)],
        )


def patch_exhibition(exhibition_id: int, body: ExhibitionPatch) -> ExhibitionDetail:
    """전시장 정보 및 포함된 사진 목록(최대 6장)을 수정한다."""
    with get_db(commit=True) as cursor:
        cursor.execute("SELECT id FROM dbo.exhibitions WHERE id = ?", exhibition_id)
        if not cursor.fetchone():
            raise HTTPException(status_code=404, detail="전시장을 찾을 수 없습니다.")

        if body.keyword is not None:
            clean_kw = body.keyword.strip() or None
            cursor.execute(
                "UPDATE dbo.exhibitions SET keyword = ? WHERE id = ?",
                clean_kw,
                exhibition_id,
            )
        if body.keywords is not None:
            kw_list = [k.strip() for k in body.keywords if k.strip()]
            cursor.execute(
                "UPDATE dbo.exhibitions SET keywords_json = ? WHERE id = ?",
                json.dumps(kw_list, ensure_ascii=False) if kw_list else None,
                exhibition_id,
            )
        if body.title is not None:
            cursor.execute(
                "UPDATE dbo.exhibitions SET title = ? WHERE id = ?",
                body.title,
                exhibition_id,
            )
        if body.description is not None:
            cursor.execute(
                "UPDATE dbo.exhibitions SET description = ? WHERE id = ?",
                body.description,
                exhibition_id,
            )

        if body.rooms is not None or body.photo_ids is not None:
            if body.rooms is not None:
                item_pairs = [(it.photoId, it.description) for r in body.rooms for it in r.items]
            else:
                item_pairs = [(pid, None) for pid in (body.photo_ids or [])]
            _validate_and_check_photos(cursor, [pid for pid, _ in item_pairs])
            cursor.execute(
                "DELETE FROM dbo.exhibition_photos WHERE exhibition_id = ?",
                exhibition_id,
            )
            for idx, (pid, item_desc) in enumerate(item_pairs):
                cursor.execute(
                    "INSERT INTO dbo.exhibition_photos (exhibition_id, photo_id, sort_order, description) "
                    "VALUES (?, ?, ?, ?)",
                    exhibition_id,
                    pid,
                    idx,
                    item_desc,
                )

        cursor.execute(
            "SELECT id, nickname, keyword, keywords_json, title, description, created_at "
            "FROM dbo.exhibitions WHERE id = ?",
            exhibition_id,
        )
        row = cursor.fetchone()
        photos, room_items = _fetch_exhibition_photos_and_items(cursor, exhibition_id)
        cover_thumb = (
            photos[0].thumb_url or photos[0].blob_url or photos[0].thumb_path or photos[0].blob_path
            if photos
            else None
        )
        return ExhibitionDetail(
            id=int(row[0]),
            nickname=row[1],
            keyword=row[2],
            keywords=_parse_keywords_json(row[3], row[2]),
            title=row[4],
            description=row[5],
            photo_count=len(photos),
            photoCount=len(photos),
            roomCount=1,
            cover_thumb_url=cover_thumb,
            cover=cover_thumb,
            created_at=row[6],
            photos=photos,
            rooms=[ExhibitionRoomOut(id=int(row[0]), name="전시실", items=room_items)],
        )


def delete_exhibition(exhibition_id: int) -> None:
    """전시장을 삭제한다."""
    with get_db(commit=True) as cursor:
        cursor.execute("DELETE FROM dbo.exhibitions WHERE id = ?", exhibition_id)
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="전시장을 찾을 수 없습니다.")
