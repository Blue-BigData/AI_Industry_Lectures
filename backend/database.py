"""
database.py – Azure SQL Database 연결, 트랜잭션 및 스키마 초기화
"""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import re
from typing import Iterator, Optional

import pyodbc

from config import settings


class DatabaseConfigError(RuntimeError):
    """데이터베이스 설정 누락 오류"""


def get_connection() -> pyodbc.Connection:
    """Azure SQL Database 연결 객체를 반환한다."""
    conn_str = settings.sql_connection_string
    if not conn_str:
        raise DatabaseConfigError(
            "SQL_CONNECTION_STRING 환경 변수가 설정되지 않았습니다. "
            ".env 파일을 확인하세요."
        )
    return pyodbc.connect(conn_str)


@contextmanager
def get_db(commit: bool = False) -> Iterator[pyodbc.Cursor]:
    """트랜잭션 및 리소스 정리를 보장하는 DB 커서 컨텍스트 매니저."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        yield cursor
        if commit:
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()


def ensure_user(cursor: pyodbc.Cursor, nickname: Optional[str]) -> Optional[int]:
    """닉네임이 주어지면 users 테이블에서 조회하거나 새로 등록 후 user_id를 반환한다."""
    if not nickname or not nickname.strip():
        return None
    clean_nick = nickname.strip()

    cursor.execute("SELECT id FROM dbo.users WHERE nickname = ?", clean_nick)
    row = cursor.fetchone()
    if row:
        return int(row[0])

    try:
        cursor.execute(
            "INSERT INTO dbo.users (nickname) OUTPUT INSERTED.id VALUES (?)",
            clean_nick,
        )
        inserted = cursor.fetchone()
        return int(inserted[0]) if inserted else None
    except pyodbc.IntegrityError:
        cursor.execute("SELECT id FROM dbo.users WHERE nickname = ?", clean_nick)
        row = cursor.fetchone()
        return int(row[0]) if row else None


def init_db() -> None:
    """schema.sql을 읽어 데이터베이스 테이블과 인덱스를 초기화한다."""
    schema_path = Path(__file__).resolve().parent / "schema.sql"
    raw_sql = schema_path.read_text(encoding="utf-8")

    # T-SQL 배치 구분자(GO) 단위로 분할 실행
    batches = [
        batch.strip()
        for batch in re.split(r"(?im)^\s*GO\s*$", raw_sql)
        if batch.strip()
    ]

    with get_db(commit=True) as cursor:
        for batch in batches:
            lines = [line for line in batch.splitlines() if line.strip() and not line.strip().startswith("--")]
            if not lines:
                continue
            cursor.execute(batch)


def test_connection() -> bool:
    """데이터베이스 연결 테스트. 성공 시 True, 실패 시 False 반환."""
    try:
        with get_db(commit=False) as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        return True
    except Exception as exc:
        print(f"DB 연결 실패: {exc}")
        return False
