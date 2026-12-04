"""
tests/test_services.py – 서비스 계층 비즈니스 로직 및 예외 처리 단위 테스트
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import sys
from typing import Any, List, Optional
from unittest.mock import patch

from fastapi import HTTPException
import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from schemas.ai import AIAnalysisRequest, AIKeywordInput, EdgeInput
from schemas.exhibition import ExhibitionCreate
from schemas.photo import KeywordPatch, KeywordsPatchRequest
from services import ai_service, exhibition_service, graph_service, photo_service


class FakeCursor:
    """간단한 응답 큐 기반 가짜 pyodbc Cursor (단위 테스트 전용)"""

    def __init__(self, fetchone_results: Optional[List[Any]] = None, fetchall_results: Optional[List[Any]] = None, rowcount: int = 1):
        self.fetchone_queue = list(fetchone_results or [])
        self.fetchall_queue = list(fetchall_results or [])
        self.rowcount = rowcount
        self.executed: List[tuple[str, tuple[Any, ...]]] = []

    def execute(self, sql: str, *params: Any) -> "FakeCursor":
        self.executed.append((sql, params))
        return self

    def fetchone(self) -> Any:
        if self.fetchone_queue:
            return self.fetchone_queue.pop(0)
        return None

    def fetchall(self) -> List[Any]:
        if self.fetchall_queue:
            return self.fetchall_queue.pop(0)
        return []


def _make_fake_get_db(cursor: FakeCursor):
    @contextmanager
    def _fake_get_db(commit: bool = False):
        yield cursor

    return _fake_get_db


def test_exhibition_service_missing_photo_raises_404():
    # 요청은 [1, 999]인데 DB에는 [1]만 존재하는 경우
    cursor = FakeCursor(fetchall_results=[[(1,)]])
    body = ExhibitionCreate(
        nickname="민수",
        title="테스트 전시",
        photo_ids=[1, 999],
    )
    with patch("services.exhibition_service.get_db", _make_fake_get_db(cursor)):
        with pytest.raises(HTTPException) as exc_info:
            exhibition_service.create_exhibition(body)
    assert exc_info.value.status_code == 404
    assert "999" in exc_info.value.detail


def test_exhibition_service_over_6_photos_raises_400():
    cursor = FakeCursor()
    with pytest.raises(HTTPException) as exc_info:
        exhibition_service._validate_and_check_photos(cursor, [1, 2, 3, 4, 5, 6, 7])
    assert exc_info.value.status_code == 400
    assert "6장" in exc_info.value.detail


def test_upsert_keyword_reuses_existing_keyword():
    # SELECT id, prompts_en, vector -> (42, "ocean", b"\x00\x00\x80?")
    cursor = FakeCursor(fetchone_results=[(42, "ocean", b"\x00\x00\x80?")])
    kw_id = photo_service.upsert_keyword(cursor, name_ko=" 바다 ", category="자연")
    assert kw_id == 42
    # INSERT가 호출되지 않고 SELECT 1건만 실행되었는지 확인
    assert len(cursor.executed) == 1
    assert "SELECT id" in cursor.executed[0][0]


def test_upsert_keyword_inserts_when_not_found():
    cursor = FakeCursor(fetchone_results=[None, (77,)])
    kw_id = photo_service.upsert_keyword(cursor, name_ko="신규키워드", category="감성")
    assert kw_id == 77
    assert any("INSERT INTO dbo.keywords" in sql for sql, _ in cursor.executed)


def test_ai_analysis_dedupes_keywords_and_preserves_user_source():
    # 1) photo exists (id=5, embedding=None)
    # 2) upsert_keyword("바다") -> existing id=10
    # 3) get_photo_keywords -> fetchall
    cursor = FakeCursor(
        fetchone_results=[
            (5, None),
            (10, "sea", None),
        ],
        fetchall_results=[
            [(10, "바다", "자연", 0.92, "ai")],
        ],
    )
    req = AIAnalysisRequest(
        photo_id=5,
        embedding=[0.5, 0.5],
        keywords=[
            AIKeywordInput(name_ko="바다", category="자연", score=0.7),
            AIKeywordInput(name_ko="바다", category="자연", score=0.92),
        ],
        replace_ai_keywords=True,
        recompute_edges=False,
    )
    with patch("services.ai_service.get_db", _make_fake_get_db(cursor)):
        resp = ai_service.process_ai_analysis(req)

    assert resp.photo_id == 5
    assert resp.embedding_saved is True
    assert len(resp.saved_keywords) == 1
    assert resp.saved_keywords[0].score == 0.92
    # source = 'ai'만 삭제했는지 검증
    delete_queries = [sql for sql, _ in cursor.executed if "DELETE FROM dbo.photo_keywords" in sql]
    assert len(delete_queries) == 1
    assert "source = 'ai'" in delete_queries[0]


def test_upsert_edges_rejects_self_loop():
    with pytest.raises(HTTPException) as exc_info:
        graph_service.upsert_edges_batch([EdgeInput(src_id=3, dst_id=3, weight=0.9)])
    assert exc_info.value.status_code == 400


def test_delete_photo_cleans_edges_before_photo():
    cursor = FakeCursor(fetchone_results=[("originals/a.jpg", "thumbnails/a_thumb.jpg")])
    with patch("services.photo_service.get_db", _make_fake_get_db(cursor)), patch(
        "services.photo_service.delete_photo_blobs"
    ) as mock_del_blobs:
        photo_service.delete_photo(12)

    sqls = [sql for sql, _ in cursor.executed]
    edge_del_idx = next(i for i, s in enumerate(sqls) if "DELETE FROM dbo.edges" in s)
    photo_del_idx = next(i for i, s in enumerate(sqls) if "DELETE FROM dbo.photos" in s)
    assert edge_del_idx < photo_del_idx
    mock_del_blobs.assert_called_once_with("originals/a.jpg", "thumbnails/a_thumb.jpg")


def test_patch_photo_keywords_missing_photo_raises_404():
    cursor = FakeCursor(fetchone_results=[None])
    body = KeywordsPatchRequest(
        keywords=[KeywordPatch(name_ko="노을", score=0.9, source="user")]
    )
    with patch("services.photo_service.get_db", _make_fake_get_db(cursor)):
        with pytest.raises(HTTPException) as exc_info:
            photo_service.patch_photo_keywords(999, body)
    assert exc_info.value.status_code == 404


def test_ai_request_requires_env_config():
    with patch("services.ai_service.settings") as mock_settings:
        mock_settings.ai_service_url = ""
        mock_settings.ai_service_key = ""
        with pytest.raises(HTTPException) as exc_info:
            ai_service._get_ai_headers()
    assert exc_info.value.status_code == 503


def test_ai_request_sends_x_api_key_header_and_blocks_unsafe_422():
    import httpx

    captured = {}

    class FakeResp:
        def __init__(self, status_code: int, data: dict):
            self.status_code = status_code
            self._data = data
            self.text = str(data)

        def json(self):
            return self._data

    class FakeClient:
        def __init__(self, timeout: float):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def request(self, method, url, headers=None, params=None, json=None, files=None, data=None):
            captured["headers"] = headers
            captured["url"] = url
            if url.endswith("/ai/check"):
                return FakeResp(200, {"Hate": 4, "SelfHarm": 0, "Sexual": 0, "Violence": 0, "max_severity": 4, "status": "차단", "allowed": False})
            return FakeResp(200, {"status": "ok"})

    with patch("services.ai_service.settings") as mock_settings, patch.object(
        httpx, "Client", FakeClient
    ):
        mock_settings.ai_service_url = "https://ai.example.com"
        mock_settings.ai_service_key = "secret-test-key"
        mock_settings.AI_REQUEST_TIMEOUT_SECONDS = 30.0

        res = ai_service.get_remote_ai_health()
        assert res.status == "ok"
        assert captured["headers"] == {"X-API-Key": "secret-test-key"}

        with pytest.raises(HTTPException) as exc_info:
            ai_service.call_ai_check(b"fake-bytes", "bad.jpg", "image/jpeg")
        assert exc_info.value.status_code == 422


def test_dedupe_remote_keywords_handles_none_score_and_duplicate_ko():
    raw = [
        {"label": "color", "ko": "색", "score": 0.1228, "source": "ai"},
        {"label": "colour", "ko": "색", "score": 0.1223, "source": "ai"},
        {"label": "user:바다", "ko": "바다", "score": None, "source": "user"},
        {"label": "sea", "ko": "바다", "score": 0.344, "source": "user"},
    ]
    deduped = {item["ko"]: item for item in ai_service._dedupe_remote_keywords(raw)}
    assert len(deduped) == 2
    assert deduped["색"]["label"] == "color"
    assert deduped["색"]["score"] == 0.1228
    assert deduped["바다"]["label"] == "sea"
    assert deduped["바다"]["source"] == "user"
    assert deduped["바다"]["score"] == 0.344


def test_dedupe_remote_keywords_none_score_defaults_to_1():
    raw = [{"label": "user:추억", "ko": "추억", "score": None, "source": "user"}]
    deduped = ai_service._dedupe_remote_keywords(raw)
    assert len(deduped) == 1
    assert deduped[0]["score"] == 1.0
    assert deduped[0]["source"] == "user"


def test_auth_password_hash_and_token_roundtrip():
    from services.auth_service import (
        create_access_token,
        decode_access_token,
        hash_password,
        verify_password,
    )

    hashed = hash_password("pass1234")
    assert verify_password("pass1234", hashed) is True
    assert verify_password("wrong", hashed) is False

    token = create_access_token(7, "test@test.com", "테스터")
    user = decode_access_token(token)
    assert user is not None
    assert user.id == 7
    assert user.email == "test@test.com"
    assert user.nickname == "테스터"


def test_patch_photo_keywords_normalizes_percent_score_and_syncs_list():
    cursor = FakeCursor(
        fetchone_results=[(1,), (50, None, None)],
        fetchall_results=[[(50, "하와이", "general", 1.0, "user")]],
    )
    body = KeywordsPatchRequest(
        keywords=[KeywordPatch(text="하와이", score=100, source="user")]
    )
    with patch("services.photo_service.get_db", _make_fake_get_db(cursor)):
        res = photo_service.patch_photo_keywords(1, body)

    assert res.keywords[0].text == "하와이"
    assert res.keywords[0].score == 100.0
    # text 기반 전체 동기화 시 기존 키워드 삭제 후 저장했는지 확인
    assert any("DELETE FROM dbo.photo_keywords WHERE photo_id = ?" in sql for sql, _ in cursor.executed)
    merge_calls = [params for sql, params in cursor.executed if "MERGE dbo.photo_keywords" in sql]
    assert len(merge_calls) == 1
    # DB에 저장되는 score가 1.0으로 정규화되었는지 확인
    assert merge_calls[0][2] == 1.0

