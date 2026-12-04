"""
routers/auth.py – 회원가입 및 로그인 API
"""

from fastapi import APIRouter

from schemas.auth import AuthUserOut, LoginRequest, LoginResponse, SignupRequest
from services import auth_service

router = APIRouter(prefix="/api/auth", tags=["Auth"])


@router.post(
    "/signup",
    response_model=AuthUserOut,
    status_code=201,
    summary="회원가입",
    description="이메일, 비밀번호, 닉네임으로 계정을 생성한다.",
)
def signup(body: SignupRequest) -> AuthUserOut:
    return auth_service.signup_user(body)


@router.post(
    "/login",
    response_model=LoginResponse,
    summary="로그인",
    description="이메일과 비밀번호를 검증하고 인증 토큰과 사용자 정보를 반환한다.",
)
def login(body: LoginRequest) -> LoginResponse:
    return auth_service.login_user(body)
