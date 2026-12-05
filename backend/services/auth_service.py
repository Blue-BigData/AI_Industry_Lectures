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

from fastapi import Header, HTTPException

from config import settings
from database import get_db
from schemas.auth import AuthUserOut, LoginRequest, LoginResponse, SignupRequest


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


def signup_user(body: SignupRequest) -> AuthUserOut:
    """새 계정을 등록한다."""
    email = body.email.lower()
    nickname = body.nickname
    pw_hash = hash_password(body.password)

    with get_db(commit=True) as cursor:
        cursor.execute("SELECT id FROM dbo.users WHERE email = ?", email)
        if cursor.fetchone():
            raise HTTPException(status_code=409, detail="이미 가입된 이메일이에요.")

        cursor.execute("SELECT id, email FROM dbo.users WHERE nickname = ?", nickname)
        existing_nick = cursor.fetchone()
        if existing_nick:
            # 이메일 없이 임시로 생성된 닉네임 레코드면 해당 레코드에 이메일/비밀번호를 연결
            if existing_nick[1] is None:
                uid = int(existing_nick[0])
                cursor.execute(
                    "UPDATE dbo.users SET email = ?, password_hash = ? WHERE id = ?",
                    email,
                    pw_hash,
                    uid,
                )
                return AuthUserOut(id=uid, email=email, nickname=nickname)
            raise HTTPException(status_code=409, detail="이미 사용 중인 닉네임이에요.")

        cursor.execute(
            "INSERT INTO dbo.users (email, password_hash, nickname) "
            "OUTPUT INSERTED.id, INSERTED.email, INSERTED.nickname "
            "VALUES (?, ?, ?)",
            email,
            pw_hash,
            nickname,
        )
        row = cursor.fetchone()
        return AuthUserOut(id=int(row[0]), email=row[1], nickname=row[2])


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



def get_current_user(authorization: Optional[str] = Header(default=None)) -> AuthUserOut:
    """유효한 Bearer 토큰을 필수로 요구하고 DB에 존재하는 사용자를 반환한다."""
    if not authorization:
        raise HTTPException(status_code=401, detail="로그인이 필요합니다.")
    parts = authorization.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise HTTPException(status_code=401, detail="인증 토큰 형식이 올바르지 않습니다.")

    user = decode_access_token(parts[1].strip())
    if user is None:
        raise HTTPException(status_code=401, detail="인증 토큰이 유효하지 않습니다.")

    # 서명된 토큰이어도 DB에서 삭제된 계정이면 접근을 차단한다.
    with get_db(commit=False) as cursor:
        cursor.execute(
            "SELECT id, email, nickname FROM dbo.users WHERE id = ?",
            user.id,
        )
        row = cursor.fetchone()
        if not row:
            raise HTTPException(status_code=401, detail="사용자 계정을 찾을 수 없습니다.")

    return AuthUserOut(id=int(row[0]), email=row[1] or user.email, nickname=row[2])
