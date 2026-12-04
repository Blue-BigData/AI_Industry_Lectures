"""
schemas/auth.py – 회원가입 및 로그인 스키마
"""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator


class SignupRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=4, max_length=128)
    nickname: str = Field(..., min_length=1, max_length=50)

    @field_validator("email", "nickname")
    @classmethod
    def strip_required(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("공백만 입력할 수 없습니다.")
        return cleaned


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def strip_email(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("이메일을 입력하세요.")
        return cleaned


class AuthUserOut(BaseModel):
    id: int
    email: str
    nickname: str


class LoginResponse(BaseModel):
    token: str
    user: AuthUserOut
