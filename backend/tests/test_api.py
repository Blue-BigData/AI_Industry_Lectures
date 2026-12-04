"""
tests/test_api.py – FastAPI 백엔드 API 검증 및 단위 테스트
"""

from __future__ import annotations

from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
import sys
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image
import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from main import app
from schemas.ai import (
    AIAnalysisResponse,
    AIEdgesSyncResponse,
    AIGraphRecomputeResponse,
    AIKeywordSuggestion,
    AIKeywordsApplyResponse,
    AIKeywordsResolveResponse,
    AIRecommendResponse,
    AIRecommendedPhoto,
    AISafetyResult,
    RemoteAIAnalyzeResponse,
    RemoteAIHealthResponse,
)
from schemas.exhibition import ExhibitionDetail, ExhibitionOut
from schemas.graph import GraphEdge, GraphNode, GraphOut, KeywordNode, PhotoKeywordEdge, RelatedPhoto
from schemas.guestbook import GuestbookOut
from schemas.photo import KeywordScore, PhotoDetail, PhotoOut
from services.graph_service import cosine_similarity, pack_vector, unpack_vector
from services.storage_service import _create_thumbnail_bytes

client = TestClient(app)


def _sample_photo_out(photo_id: int = 1) -> PhotoOut:
    return PhotoOut(
        id=photo_id,
        blob_path=f"originals/{photo_id}.jpg",
        thumb_path=f"thumbnails/{photo_id}_thumb.jpg",
        blob_url=f"https://example.blob.core.windows.net/photos/{photo_id}.jpg",
        thumb_url=f"https://example.blob.core.windows.net/photos/{photo_id}_thumb.jpg",
        nickname="민수",
        is_analyzed=False,
        created_at=datetime.now(timezone.utc),
    )


def _sample_photo_detail(photo_id: int = 1) -> PhotoDetail:
    return PhotoDetail(
        id=photo_id,
        blob_path=f"originals/{photo_id}.jpg",
        thumb_path=f"thumbnails/{photo_id}_thumb.jpg",
        blob_url=f"https://example.blob.core.windows.net/photos/{photo_id}.jpg",
        thumb_url=f"https://example.blob.core.windows.net/photos/{photo_id}_thumb.jpg",
        nickname="민수",
        is_analyzed=True,
        created_at=datetime.now(timezone.utc),
        keywords=[
            KeywordScore(
                keyword_id=1,
                name_ko="바다",
                category="자연",
                score=0.95,
                source="ai",
            )
        ],
    )


# ──────────────────────────────────────────────
# 1. Health & Utility Tests
# ──────────────────────────────────────────────

def test_root():
    resp = client.get("/")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["project"] == "Memory Graph"


def test_health_endpoint():
    with patch("routers.health.test_connection", return_value=True), patch(
        "routers.health.is_storage_configured", return_value=True
    ):
        resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {
        "server": "ok",
        "database": "connected",
        "blob_storage": "configured",
    }


def test_init_db_endpoint():
    with patch("routers.health.init_db", return_value=None):
        resp = client.post("/init-db")
    assert resp.status_code == 200
    assert "완료" in resp.json()["message"]


# ──────────────────────────────────────────────
# 2. Vector & Image Processing Unit Tests
# ──────────────────────────────────────────────

def test_vector_pack_unpack_and_cosine():
    v1 = [1.0, 0.0, 0.0]
    v2 = [1.0, 1.0, 0.0]
    packed = pack_vector(v1)
    unpacked = unpack_vector(packed)
    assert unpacked == pytest.approx(v1, abs=1e-6)
    assert cosine_similarity(v1, v1) == pytest.approx(1.0, abs=1e-6)
    assert cosine_similarity(v1, v2) == pytest.approx(0.7071067, abs=1e-5)
    assert cosine_similarity([0.0, 0.0], [1.0, 0.0]) == 0.0


def test_thumbnail_generation():
    img = Image.new("RGBA", (1200, 800), color=(100, 150, 200, 255))
    buf = BytesIO()
    img.save(buf, format="PNG")
    thumb_bytes = _create_thumbnail_bytes(buf.getvalue())

    with Image.open(BytesIO(thumb_bytes)) as thumb:
        assert thumb.format == "JPEG"
        assert max(thumb.size) <= 400


# ──────────────────────────────────────────────
# 3. Photos & Keywords Validation Tests
# ──────────────────────────────────────────────

def test_upload_photo_success():
    img = Image.new("RGB", (100, 100), color=(255, 0, 0))
    buf = BytesIO()
    img.save(buf, format="JPEG")
    buf.seek(0)

    with patch(
        "routers.photos.photo_service.create_photo_from_upload",
        return_value=_sample_photo_out(10),
    ):
        resp = client.post(
            "/api/photos",
            files={"file": ("test.jpg", buf, "image/jpeg")},
            data={"nickname": "민수"},
        )
    assert resp.status_code == 201
    assert resp.json()["id"] == 10


def test_upload_photo_invalid_extension_rejected():
    # 실제 storage_service 검증 로직 실행 (DB/Azure 설정 없어도 400 반환)
    resp = client.post(
        "/api/photos",
        files={"file": ("malicious.exe", b"not-an-image", "application/octet-stream")},
    )
    assert resp.status_code == 400


def test_get_photo_detail():
    with patch(
        "routers.photos.photo_service.get_photo_detail",
        return_value=_sample_photo_detail(1),
    ):
        resp = client.get("/api/photos/1")
    assert resp.status_code == 200
    data = resp.json()
    assert data["id"] == 1
    assert data["keywords"][0]["name_ko"] == "바다"


def test_patch_keywords_validation_requires_id_or_name():
    resp = client.patch(
        "/api/photos/1/keywords",
        json={"keywords": [{"score": 0.8}]},
    )
    assert resp.status_code == 422


# ──────────────────────────────────────────────
# 4. AI Analysis & Graph Endpoints Tests
# ──────────────────────────────────────────────

def test_ai_analysis_endpoint():
    mock_resp = AIAnalysisResponse(
        message="AI 분석 결과 저장 완료",
        photo_id=1,
        embedding_saved=True,
        saved_keywords=[
            KeywordScore(
                keyword_id=1,
                name_ko="노을",
                category="자연",
                score=0.91,
                source="ai",
            )
        ],
        edges_updated=2,
    )
    with patch("routers.ai.ai_service.process_ai_analysis", return_value=mock_resp):
        resp = client.post(
            "/api/ai/analysis",
            json={
                "photo_id": 1,
                "embedding": [0.1, 0.2, 0.3],
                "keywords": [
                    {
                        "name_ko": "노을",
                        "category": "자연",
                        "prompts_en": "sunset sky",
                        "score": 0.91,
                    }
                ],
            },
        )
    assert resp.status_code == 200
    assert resp.json()["embedding_saved"] is True
    assert resp.json()["edges_updated"] == 2


def test_remote_ai_endpoints():
    with patch(
        "routers.ai.ai_service.get_remote_ai_health",
        return_value=RemoteAIHealthResponse(status="ok", model="google/siglip2-base-patch16-224", loaded=True),
    ):
        health_resp = client.get("/api/ai/health")
    assert health_resp.status_code == 200
    assert health_resp.json()["loaded"] is True

    with patch(
        "routers.ai.ai_service.resolve_keyword_via_ai",
        return_value=AIKeywordsResolveResponse(
            input="바다",
            keyword="바다",
            label="user:바다",
            ko="바다",
            kind="user",
            suggestions=[AIKeywordSuggestion(label="sea", ko="바다", sim=1.0, exact=True)],
        ),
    ):
        res_resp = client.get("/api/ai/keywords/resolve", params={"text": "바다"})
    assert res_resp.status_code == 200
    assert res_resp.json()["suggestions"][0]["label"] == "sea"

    with patch(
        "routers.ai.ai_service.analyze_photo_via_ai",
        return_value=RemoteAIAnalyzeResponse(
            message="외부 AI 분석 및 DB 저장 완료",
            photo_id=1,
            safety=AISafetyResult(status="통과", allowed=True),
            embedding_dim=768,
            saved_keywords=[
                KeywordScore(keyword_id=1, name_ko="바다", category="general", score=0.9, source="ai")
            ],
            edges_updated=1,
        ),
    ):
        ana_resp = client.post("/api/ai/photos/1/analyze", data={"keywords": "바다"})
    assert ana_resp.status_code == 200
    assert ana_resp.json()["embedding_dim"] == 768

    with patch(
        "routers.ai.ai_service.apply_keywords_via_ai",
        return_value=AIKeywordsApplyResponse(
            message="AI 키워드 적용 및 저장 완료",
            photo_id=1,
            saved_keywords=[
                KeywordScore(keyword_id=1, name_ko="바다", category="general", score=0.34, source="user")
            ],
            edges_updated=1,
        ),
    ):
        apply_resp = client.post(
            "/api/ai/photos/1/keywords/apply",
            json={"add": ["바다"], "accept": ["sea"], "remove": []},
        )
    assert apply_resp.status_code == 200
    assert apply_resp.json()["saved_keywords"][0]["source"] == "user"

    with patch(
        "routers.ai.ai_service.sync_photo_edges_via_ai",
        return_value=AIEdgesSyncResponse(message="완료", target_id=1, edges_updated=2, edges=[]),
    ):
        edges_resp = client.post("/api/ai/photos/1/edges")
    assert edges_resp.status_code == 200
    assert edges_resp.json()["edges_updated"] == 2

    with patch(
        "routers.ai.ai_service.recompute_graph_via_ai",
        return_value=AIGraphRecomputeResponse(message="완료", photos_count=3, edges_updated=2, keyword_edges=1),
    ):
        recomp_resp = client.post("/api/ai/graph/recompute", json={})
    assert recomp_resp.status_code == 200
    assert recomp_resp.json()["photos_count"] == 3

    with patch(
        "routers.ai.ai_service.recommend_photos_via_ai",
        return_value=AIRecommendResponse(
            label="sea",
            photos=[AIRecommendedPhoto(id=1, blob_path="originals/1.jpg", score=0.9)],
        ),
    ):
        rec_resp = client.post("/api/ai/recommend", json={"label": "sea", "top_n": 6})
    assert rec_resp.status_code == 200
    assert rec_resp.json()["photos"][0]["id"] == 1


def test_graph_and_related_endpoints():
    mock_graph = GraphOut(
        nodes=[
            GraphNode(
                id=1,
                blob_path="originals/1.jpg",
                keywords=[
                    KeywordScore(
                        keyword_id=1,
                        name_ko="바다",
                        category="자연",
                        score=0.9,
                        source="ai",
                    )
                ],
            )
        ],
        edges=[GraphEdge(src_id=1, dst_id=2, weight=0.88)],
        keyword_nodes=[KeywordNode(id=1, name_ko="바다", category="자연", photo_count=1)],
        photo_keyword_edges=[PhotoKeywordEdge(photo_id=1, keyword_id=1, score=0.9, source="ai")],
    )
    with patch("routers.graph.graph_service.get_full_graph", return_value=mock_graph):
        resp = client.get("/api/graph")
    assert resp.status_code == 200
    assert len(resp.json()["nodes"]) == 1
    assert len(resp.json()["keyword_nodes"]) == 1

    with patch(
        "routers.graph.graph_service.get_related_photos",
        return_value=[RelatedPhoto(id=2, blob_path="originals/2.jpg", weight=0.88)],
    ):
        rel_resp = client.get("/api/photos/1/related")
    assert rel_resp.status_code == 200
    assert rel_resp.json()[0]["id"] == 2


# ──────────────────────────────────────────────
# 5. Exhibitions (최대 6장 제한) & Guestbook Tests
# ──────────────────────────────────────────────

def test_exhibition_max_6_photos_validation():
    resp = client.post(
        "/api/exhibitions",
        json={
            "nickname": "민수",
            "title": "과다 사진 테스트",
            "photo_ids": [1, 2, 3, 4, 5, 6, 7],
        },
    )
    assert resp.status_code == 422


def test_exhibition_duplicate_photos_rejected():
    resp = client.post(
        "/api/exhibitions",
        json={
            "nickname": "민수",
            "title": "중복 사진 테스트",
            "photo_ids": [1, 1, 2],
        },
    )
    assert resp.status_code == 422


def test_exhibition_patch_max_6_photos_validation():
    resp = client.patch(
        "/api/exhibitions/1",
        json={"photo_ids": [1, 2, 3, 4, 5, 6, 7]},
    )
    assert resp.status_code == 422


def test_exhibition_create_and_guestbook():
    mock_exh = ExhibitionDetail(
        id=1,
        nickname="민수",
        keyword="바다",
        title="여름 기록",
        description="바다 여행",
        photo_count=2,
        created_at=datetime.now(timezone.utc),
        photos=[_sample_photo_out(1), _sample_photo_out(2)],
    )
    with patch("routers.exhibitions.exhibition_service.create_exhibition", return_value=mock_exh):
        resp = client.post(
            "/api/exhibitions",
            json={
                "nickname": "민수",
                "keyword": "바다",
                "title": "여름 기록",
                "description": "바다 여행",
                "photo_ids": [1, 2],
            },
        )
    assert resp.status_code == 201
    assert resp.json()["photo_count"] == 2

    mock_gb = GuestbookOut(
        id=1,
        exhibition_id=1,
        nickname="지영",
        text="멋진 전시예요!",
        created_at=datetime.now(timezone.utc),
    )
    with patch("routers.guestbook.guestbook_service.create_guestbook", return_value=mock_gb):
        gb_resp = client.post(
            "/api/exhibitions/1/guestbook",
            json={"nickname": "지영", "text": "멋진 전시예요!"},
        )
    assert gb_resp.status_code == 201
    assert gb_resp.json()["nickname"] == "지영"


def test_guestbook_blank_text_rejected():
    resp = client.post(
        "/api/exhibitions/1/guestbook",
        json={"nickname": "   ", "text": "내용"},
    )
    assert resp.status_code == 422
    assert "message" in resp.json()


# ──────────────────────────────────────────────
# 6. Frontend Compatibility & Auth Tests
# ──────────────────────────────────────────────

def test_auth_signup_and_login_endpoints():
    from schemas.auth import AuthUserOut, LoginResponse

    with patch(
        "routers.auth.auth_service.signup_user",
        return_value=AuthUserOut(id=1, email="test@test.com", nickname="테스터"),
    ):
        s_resp = client.post(
            "/api/auth/signup",
            json={"email": "test@test.com", "password": "1234", "nickname": "테스터"},
        )
    assert s_resp.status_code == 201
    assert s_resp.json()["nickname"] == "테스터"

    with patch(
        "routers.auth.auth_service.login_user",
        return_value=LoginResponse(
            token="mock.jwt.token",
            user=AuthUserOut(id=1, email="test@test.com", nickname="테스터"),
        ),
    ):
        l_resp = client.post(
            "/api/auth/login",
            json={"email": "test@test.com", "password": "1234"},
        )
    assert l_resp.status_code == 200
    assert l_resp.json()["token"] == "mock.jwt.token"
    assert l_resp.json()["user"]["email"] == "test@test.com"


def test_frontend_exhibition_rooms_and_guestbook_format():
    from schemas.exhibition import ExhibitionRoomItemOut, ExhibitionRoomOut

    mock_exh = ExhibitionDetail(
        id=1,
        nickname="나",
        keyword="바다",
        keywords=["바다", "하늘"],
        title="바다 전시",
        photo_count=2,
        photoCount=2,
        cover_thumb_url="https://example.com/1.jpg",
        created_at=datetime.now(timezone.utc),
        photos=[_sample_photo_out(1), _sample_photo_out(2)],
        rooms=[
            ExhibitionRoomOut(
                id=1,
                name="전시실",
                items=[
                    ExhibitionRoomItemOut(photoId=1, url="https://example.com/1.jpg", description="설명1"),
                    ExhibitionRoomItemOut(photoId=2, url="https://example.com/2.jpg", description="설명2"),
                ],
            )
        ],
    )
    with patch("routers.exhibitions.exhibition_service.create_exhibition", return_value=mock_exh):
        resp = client.post(
            "/api/exhibitions",
            json={
                "title": "바다 전시",
                "centerKeyword": "바다",
                "keywords": ["바다", "하늘"],
                "rooms": [
                    {
                        "name": "전시실",
                        "items": [
                            {"photoId": 1, "description": "설명1"},
                            {"photoId": 2, "description": "설명2"},
                        ],
                    }
                ],
            },
        )
    assert resp.status_code == 201
    data = resp.json()
    assert data["owner"] == "나"
    assert data["centerKeyword"] == "바다"
    assert data["photoCount"] == 2
    assert data["rooms"][0]["items"][0]["photoId"] == 1

    mock_gb = GuestbookOut(
        id=1,
        exhibition_id=1,
        nickname="지영",
        text="좋아요!",
        color=2,
        created_at=datetime.now(timezone.utc),
    )
    with patch("routers.guestbook.guestbook_service.create_guestbook", return_value=mock_gb):
        gb_resp = client.post(
            "/api/exhibitions/1/guestbook",
            json={"author": "지영", "content": "좋아요!", "color": 2},
        )
    assert gb_resp.status_code == 201
    gb = gb_resp.json()
    assert gb["author"] == "지영"
    assert gb["content"] == "좋아요!"
    assert gb["color"] == 2


def test_frontend_patch_keywords_text_and_percent_score():
    from schemas.photo import KeywordsPatchResponse

    mock_kw = KeywordsPatchResponse(
        message="키워드 수정 완료",
        photo_id=1,
        keywords=[
            KeywordScore(keyword_id=1, name_ko="하와이", category="general", score=100, source="user")
        ],
    )
    with patch("routers.photos.photo_service.patch_photo_keywords", return_value=mock_kw):
        resp = client.patch(
            "/api/photos/1/keywords",
            json={"keywords": [{"text": "하와이", "score": 100, "source": "user"}]},
        )
    assert resp.status_code == 200
    assert resp.json()["keywords"][0]["text"] == "하와이"
    assert resp.json()["keywords"][0]["score"] == 100
