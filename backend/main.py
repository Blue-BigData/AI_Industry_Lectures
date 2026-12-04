"""
main.py – Memory Graph FastAPI 애플리케이션 진입점
"""

from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
import pyodbc

from config import settings
from database import DatabaseConfigError
from routers import ai, auth, exhibitions, graph, guestbook, health, photos

app = FastAPI(
    title=settings.APP_TITLE,
    description=settings.APP_DESCRIPTION,
    version=settings.APP_VERSION,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(HTTPException)
async def http_exception_handler(
    request: Request, exc: HTTPException
) -> JSONResponse:
    msg = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail, "message": msg},
    )

def make_json_safe(value):
    if isinstance(value, BaseException):
        return str(value)

    if isinstance(value, dict):
        return {
            key: make_json_safe(item)
            for key, item in value.items()
        }

    if isinstance(value, list):
        return [make_json_safe(item) for item in value]

    return value

@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    errors = make_json_safe(exc.errors())

    first_msg = (
        errors[0].get("msg", "요청 값이 올바르지 않습니다.")
        if errors else "요청 값이 올바르지 않습니다."
    )

    return JSONResponse(
        status_code=422,
        content={
            "detail": errors,
            "message": first_msg
        }
    )


@app.exception_handler(DatabaseConfigError)
async def database_config_exception_handler(
    request: Request, exc: DatabaseConfigError
) -> JSONResponse:
    msg = str(exc)
    return JSONResponse(status_code=503, content={"detail": msg, "message": msg})


@app.exception_handler(pyodbc.Error)
async def pyodbc_exception_handler(
    request: Request, exc: pyodbc.Error
) -> JSONResponse:
    msg = f"데이터베이스 처리 중 오류가 발생했습니다: {exc}"
    return JSONResponse(
        status_code=500,
        content={"detail": msg, "message": msg},
    )


app.include_router(health.router)
app.include_router(auth.router)
app.include_router(photos.router)
app.include_router(graph.router)
app.include_router(exhibitions.router)
app.include_router(guestbook.router)
app.include_router(ai.router)
