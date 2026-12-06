"""
services/auth_service.py – 회원가입, 로그인, 비밀번호 해싱 및 토큰 발급/검증
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from typing import Optional

from fastapi import Depends, Header, HTTPException

from config import settings
from database import get_db
from schemas.auth import AuthUserOut, LoginRequest, LoginResponse, SignupRequest
from pathlib import Path
from fastapi.security import HTTPBearer



bearer_scheme = HTTPBearer(auto_error=False)

def _token_secret() -> bytes:
    secret = os.getenv("AUTH_SECRET_KEY", "").strip()
    if not secret:
        # 별도 AUTH_SECRET_KEY가 없으면 환경설정 기반 파생 키 사용
        seed = settings.sql_connection_string or settings.ai_service_key or "memory-graph-dev-secret"
        secret = hashlib.sha256(seed.encode("utf-8")).hexdigest()
    return secret.encode("utf-8")


def hash_password(password: str) -> str:
    """PBKDF2-HMAC-SHA256으로 비밀번호를 안전하게 해싱한다."""
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000)
    return f"{salt}${dk.hex()}"


def verify_password(password: str, stored_hash: Optional[str]) -> bool:
    if not stored_hash or "$" not in stored_hash:
        return False
    salt, expected_hex = stored_hash.split("$", 1)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000)
    return hmac.compare_digest(dk.hex(), expected_hex)


def create_access_token(user_id: int, email: str, nickname: str) -> str:
    payload = {
        "sub": user_id,
        "email": email,
        "nickname": nickname,
        "iat": int(time.time()),
    }
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    b64 = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    sig = hmac.new(_token_secret(), b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{b64}.{sig}"


def decode_access_token(token: str) -> Optional[AuthUserOut]:
    if not token or "." not in token:
        return None
    try:
        b64, sig = token.split(".", 1)
        expected_sig = hmac.new(_token_secret(), b64.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected_sig):
            return None
        padded = b64 + "=" * (-len(b64) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        return AuthUserOut(
            id=int(payload["sub"]),
            email=str(payload["email"]),
            nickname=str(payload["nickname"]),
        )
    except Exception:
        return None


def get_optional_user(authorization: Optional[str] = Header(default=None)) -> Optional[AuthUserOut]:
    """Authorization: Bearer <token> 헤더가 있으면 사용자 정보를 파싱해 반환한다."""
    if not authorization:
        return None
    parts = authorization.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    return decode_access_token(parts[1].strip())

def _seed_default_photos(cursor, user_id: int, nickname: str) -> None:
    """신규 사용자에게 기본 샘플 사진 3장과 키워드를 등록한다."""

    # 이미 사진이 있는 사용자는 중복 등록하지 않는다.
    cursor.execute(
        "SELECT COUNT(*) FROM dbo.photos WHERE user_id = ?",
        user_id,
    )
    if int(cursor.fetchone()[0]) > 0:
        return

    # Azure Blob 업로드 결과 manifest 읽기
    base_dir = Path(__file__).resolve().parents[1]
    manifest_path = base_dir / "default_photos" / "manifest.json"

    if not manifest_path.exists():
        raise RuntimeError("기본 샘플 사진 manifest.json을 찾을 수 없습니다.")

    with open(manifest_path, "r", encoding="utf-8") as f:
        default_photos = json.load(f)

    # 파일별 기본 키워드
    sample_keywords = {
        "sample_1.jpg": ["고래", "바다", "물보라", "해양", "자연"],
        "sample_2.jpg": ["바다", "해변", "바위", "노을", "풍경"],
        "sample_3.jpg": ["강아지", "골든 리트리버", "반려동물", "잔디", "동물"],
    }

    for photo in default_photos:
        filename = photo["filename"]

        # 사용자 소유의 사진 레코드 생성
        cursor.execute(
            """
            INSERT INTO dbo.photos (
                user_id,
                nickname,
                blob_path,
                thumb_path,
                blob_url,
                thumb_url,
                is_sample,
                is_analyzed
            )
            OUTPUT INSERTED.id
            VALUES (?, ?, ?, ?, ?, ?, 1, 0)
            """,
            user_id,
            nickname,
            photo["blob_path"],
            photo["thumb_path"],
            photo["blob_url"],
            photo["thumb_url"],
        )

        photo_id = int(cursor.fetchone()[0])

        # 사진에 연결할 키워드 생성 또는 기존 키워드 조회
        for keyword_name in sample_keywords.get(filename, []):
            cursor.execute(
                "SELECT id FROM dbo.keywords WHERE name_ko = ?",
                keyword_name,
            )
            keyword_row = cursor.fetchone()

            if keyword_row:
                keyword_id = int(keyword_row[0])
            else:
                cursor.execute(
                    """
                    INSERT INTO dbo.keywords (category, name_ko)
                    OUTPUT INSERTED.id
                    VALUES (?, ?)
                    """,
                    "general",
                    keyword_name,
                )
                keyword_id = int(cursor.fetchone()[0])

            # 사진과 키워드 연결
            cursor.execute(
                """
                INSERT INTO dbo.photo_keywords (
                    photo_id,
                    keyword_id,
                    score,
                    source
                )
                VALUES (?, ?, ?, ?)
                """,
                photo_id,
                keyword_id,
                1.0,
                "ai",
            )

def signup_user(body: SignupRequest) -> AuthUserOut:
    """새 계정을 등록하고 기본 샘플 사진을 제공한다."""
    email = body.email.lower()
    nickname = body.nickname
    pw_hash = hash_password(body.password)

    with get_db(commit=True) as cursor:
        cursor.execute(
            "SELECT id FROM dbo.users WHERE email = ?",
            email,
        )

        if cursor.fetchone():
            raise HTTPException(
                status_code=409,
                detail="이미 가입된 이메일이에요.",
            )

        cursor.execute(
            "SELECT id, email FROM dbo.users WHERE nickname = ?",
            nickname,
        )
        existing_nick = cursor.fetchone()

        if existing_nick:
            # 기존 임시 계정을 정식 계정으로 전환
            if existing_nick[1] is None:
                uid = int(existing_nick[0])

                cursor.execute(
                    """
                    UPDATE dbo.users
                    SET email = ?, password_hash = ?
                    WHERE id = ?
                    """,
                    email,
                    pw_hash,
                    uid,
                )

                _seed_default_photos(cursor, uid, nickname)

                return AuthUserOut(
                    id=uid,
                    email=email,
                    nickname=nickname,
                )

            raise HTTPException(
                status_code=409,
                detail="이미 사용 중인 닉네임이에요.",
            )

        # 신규 사용자 생성
        cursor.execute(
            """
            INSERT INTO dbo.users (
                email,
                password_hash,
                nickname
            )
            OUTPUT INSERTED.id, INSERTED.email, INSERTED.nickname
            VALUES (?, ?, ?)
            """,
            email,
            pw_hash,
            nickname,
        )

        row = cursor.fetchone()

        user = AuthUserOut(
            id=int(row[0]),
            email=row[1],
            nickname=row[2],
        )

        # 기본 샘플 사진 등록
        _seed_default_photos(cursor, user.id, user.nickname)

        return user


def login_user(body: LoginRequest) -> LoginResponse:
    """이메일과 비밀번호를 검증하고 토큰과 사용자 정보를 반환한다."""
    email = body.email.lower()
    with get_db(commit=False) as cursor:
        cursor.execute(
            "SELECT id, email, password_hash, nickname FROM dbo.users WHERE email = ?",
            email,
        )
        row = cursor.fetchone()
        if not row or not verify_password(body.password, row[2]):
            raise HTTPException(status_code=401, detail="이메일 또는 비밀번호가 맞지 않아요.")

        user = AuthUserOut(id=int(row[0]), email=row[1], nickname=row[3])
        token = create_access_token(user.id, user.email, user.nickname)
        return LoginResponse(token=token, user=user)



def get_current_user(
    credentials = Depends(bearer_scheme),
) -> AuthUserOut:
    """유효한 Bearer 토큰을 필수로 요구하고 DB에 존재하는 사용자를 반환한다."""

    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail="로그인이 필요합니다.",
        )

    user = decode_access_token(credentials.credentials)

    if user is None:
        raise HTTPException(
            status_code=401,
            detail="인증 토큰이 유효하지 않습니다.",
        )

    with get_db(commit=False) as cursor:
        cursor.execute(
            "SELECT id, email, nickname FROM dbo.users WHERE id = ?",
            user.id,
        )
        row = cursor.fetchone()

        if not row:
            raise HTTPException(
                status_code=401,
                detail="사용자 계정을 찾을 수 없습니다.",
            )

    return AuthUserOut(
        id=int(row[0]),
        email=row[1] or user.email,
        nickname=row[2],
    )
