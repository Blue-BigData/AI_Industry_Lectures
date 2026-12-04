"""
services/guestbook_service.py – 방명록 작성 및 조회 (프론트엔드 호환)
"""

from __future__ import annotations

from typing import List

from fastapi import HTTPException

from database import ensure_user, get_db
from schemas.guestbook import GuestbookCreate, GuestbookOut


def create_guestbook(exhibition_id: int, body: GuestbookCreate) -> GuestbookOut:
    """특정 전시장에 방명록을 작성한다."""
    assert body.nickname is not None and body.text is not None
    with get_db(commit=True) as cursor:
        cursor.execute("SELECT id FROM dbo.exhibitions WHERE id = ?", exhibition_id)
        if not cursor.fetchone():
            raise HTTPException(status_code=404, detail="전시장을 찾을 수 없습니다.")

        user_id = ensure_user(cursor, body.nickname)
        cursor.execute(
            "INSERT INTO dbo.guestbook (exhibition_id, user_id, nickname, text, color) "
            "OUTPUT INSERTED.id, INSERTED.exhibition_id, INSERTED.nickname, "
            "       INSERTED.text, INSERTED.color, INSERTED.created_at "
            "VALUES (?, ?, ?, ?, ?)",
            exhibition_id,
            user_id,
            body.nickname,
            body.text,
            body.color,
        )
        row = cursor.fetchone()
        return GuestbookOut(
            id=int(row[0]),
            exhibition_id=int(row[1]),
            nickname=row[2],
            text=row[3],
            color=int(row[4]),
            created_at=row[5],
        )


def list_guestbook(
    exhibition_id: int,
    skip: int = 0,
    limit: int = 20,
) -> List[GuestbookOut]:
    """특정 전시장의 방명록 목록을 최신순으로 조회한다."""
    with get_db(commit=False) as cursor:
        cursor.execute("SELECT id FROM dbo.exhibitions WHERE id = ?", exhibition_id)
        if not cursor.fetchone():
            raise HTTPException(status_code=404, detail="전시장을 찾을 수 없습니다.")

        cursor.execute(
            "SELECT id, exhibition_id, nickname, text, color, created_at "
            "FROM dbo.guestbook WHERE exhibition_id = ? "
            "ORDER BY created_at DESC, id DESC "
            "OFFSET ? ROWS FETCH NEXT ? ROWS ONLY",
            exhibition_id,
            skip,
            limit,
        )
        return [
            GuestbookOut(
                id=int(r[0]),
                exhibition_id=int(r[1]),
                nickname=r[2],
                text=r[3],
                color=int(r[4]),
                created_at=r[5],
            )
            for r in cursor.fetchall()
        ]
