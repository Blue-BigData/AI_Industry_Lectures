"""
services/ai_service.py – AI 분석 결과 저장 및 배포된 외부 AI 서비스 HTTP 연동
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Tuple

import httpx
import pyodbc
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

from fastapi import HTTPException, UploadFile

from config import settings
from database import get_db
from schemas.ai import (
    AIAnalysisRequest,
    AIAnalysisResponse,
    AIEdgeDetail,
    AIEdgesSyncResponse,
    AIGraphRecomputeResponse,
    AIKeywordInput,
    AIKeywordSuggestion,
    AIKeywordsApplyRequest,
    AIKeywordsApplyResponse,
    AIKeywordsResolveResponse,
    AIRecommendRequest,
    AIRecommendResponse,
    AIRecommendedPhoto,
    AISafetyResult,
    RemoteAIAnalyzeResponse,
    RemoteAIHealthResponse,
)
from schemas.photo import KeywordOut, KeywordScore
from services.graph_service import pack_vector, recompute_photo_edges, unpack_vector
from services.photo_service import get_photo_keywords, upsert_keyword
from services.storage_service import download_photo_bytes, validate_and_read_upload


def is_ai_configured() -> bool:
    """외부 AI 서비스 URL과 API Key가 설정되어 있는지 확인한다."""
    return bool(settings.ai_service_url and settings.ai_service_key)


def _get_ai_headers() -> Dict[str, str]:
    if not settings.ai_service_url or not settings.ai_service_key:
        raise HTTPException(
            status_code=503,
            detail="외부 AI 서비스 설정(AI_SERVICE_URL, AI_SERVICE_KEY)이 구성되지 않았습니다.",
        )
    return {"X-API-Key": settings.ai_service_key}


def _extract_error_detail(resp: httpx.Response) -> str:
    try:
        payload = resp.json()
        if isinstance(payload, dict) and "detail" in payload:
            return str(payload["detail"])
        return str(payload)
    except Exception:
        return resp.text or f"HTTP {resp.status_code}"


def _request_ai(
    method: str,
    path: str,
    *,
    params: Optional[Dict[str, Any]] = None,
    json_body: Optional[Dict[str, Any]] = None,
    files: Optional[Dict[str, Any]] = None,
    data: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """외부 AI API에 X-API-Key 인증 헤더를 포함해 요청을 보낸다."""
    headers = _get_ai_headers()
    url = f"{settings.ai_service_url}{path}"

    try:
        with httpx.Client(timeout=settings.AI_REQUEST_TIMEOUT_SECONDS) as client:
            resp = client.request(
                method=method,
                url=url,
                headers=headers,
                params=params,
                json=json_body,
                files=files,
                data=data,
            )
    except httpx.TimeoutException as exc:
        raise HTTPException(
            status_code=504,
            detail=f"외부 AI 서비스 요청 시간이 초과되었습니다 ({path}).",
        ) from exc
    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"외부 AI 서비스에 연결할 수 없습니다: {exc}",
        ) from exc

    if resp.status_code == 422:
        raise HTTPException(status_code=422, detail=_extract_error_detail(resp))
    if resp.status_code in (401, 403):
        raise HTTPException(
            status_code=502,
            detail=f"외부 AI 서비스 인증에 실패했습니다: {_extract_error_detail(resp)}",
        )
    if resp.status_code == 503:
        raise HTTPException(
            status_code=503,
            detail=f"외부 AI 서비스를 일시적으로 사용할 수 없습니다: {_extract_error_detail(resp)}",
        )
    if resp.status_code >= 400:
        raise HTTPException(
            status_code=502,
            detail=f"외부 AI 서비스 오류가 발생했습니다 ({resp.status_code}): {_extract_error_detail(resp)}",
        )

    return resp.json()


# ──────────────────────────────────────────────
# 외부 AI API 직접 호출 클라이언트 함수
# ──────────────────────────────────────────────

def get_remote_ai_health() -> RemoteAIHealthResponse:
    """배포된 AI 서비스의 /health 상태를 조회한다."""
    data = _request_ai("GET", "/health")
    return RemoteAIHealthResponse(**data)


def call_ai_check(
    file_bytes: bytes,
    filename: str = "image.jpg",
    content_type: str = "image/jpeg",
) -> AISafetyResult:
    """외부 AI API POST /ai/check 호출 (유해성 검사)."""
    data = _request_ai(
        "POST",
        "/ai/check",
        files={"file": (filename, file_bytes, content_type)},
    )
    result = AISafetyResult(**data)
    if not result.allowed:
        raise HTTPException(
            status_code=422,
            detail=f"유해 이미지로 판별되어 차단되었습니다 (max_severity={result.max_severity}).",
        )
    return result


def call_ai_analyze(
    file_bytes: bytes,
    filename: str = "image.jpg",
    content_type: str = "image/jpeg",
) -> Dict[str, Any]:
    """외부 AI API POST /ai/analyze 호출 (임베딩 + AI 키워드 5개)."""
    return _request_ai(
        "POST",
        "/ai/analyze",
        files={"file": (filename, file_bytes, content_type)},
    )


def call_ai_upload(
    file_bytes: bytes,
    filename: str = "image.jpg",
    content_type: str = "image/jpeg",
    keywords: str = "",
) -> Dict[str, Any]:
    """외부 AI API POST /ai/upload 호출 (유해성 검사 + 임베딩 + 키워드 + 추천)."""
    data = _request_ai(
        "POST",
        "/ai/upload",
        files={"file": (filename, file_bytes, content_type)},
        data={"keywords": keywords},
    )
    safety = data.get("safety")
    if isinstance(safety, dict) and safety.get("allowed") is False:
        raise HTTPException(
            status_code=422,
            detail=f"유해 이미지로 판별되어 업로드가 차단되었습니다: {safety.get('status', '차단')}",
        )
    return data


def resolve_keyword_via_ai(text: str) -> AIKeywordsResolveResponse:
    """외부 AI API GET /ai/keywords/resolve 호출 (사용자 키워드 미리보기)."""
    clean_text = text.strip()
    if not clean_text:
        raise HTTPException(status_code=400, detail="조회할 키워드 텍스트를 입력하세요.")
    data = _request_ai("GET", "/ai/keywords/resolve", params={"text": clean_text})
    return AIKeywordsResolveResponse(**data)


def call_ai_keywords_apply(
    keywords: List[Dict[str, Any]],
    add: List[str],
    accept: List[str],
    remove: List[str],
) -> List[Dict[str, Any]]:
    """외부 AI API POST /ai/keywords/apply 호출."""
    data = _request_ai(
        "POST",
        "/ai/keywords/apply",
        json_body={
            "keywords": keywords,
            "add": add,
            "accept": accept,
            "remove": remove,
        },
    )
    return data.get("keywords", [])


def call_ai_edges(target_id: int, photos: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """외부 AI API POST /ai/edges 호출."""
    data = _request_ai(
        "POST",
        "/ai/edges",
        json_body={"target_id": target_id, "photos": photos},
    )
    return data.get("edges", [])


def call_ai_graph(photos: List[Dict[str, Any]]) -> Dict[str, Any]:
    """외부 AI API POST /ai/graph 호출."""
    return _request_ai(
        "POST",
        "/ai/graph",
        json_body={"photos": photos},
    )


def call_ai_recommend(
    label: str,
    photos: List[Dict[str, Any]],
    top_n: int = 6,
) -> Dict[str, Any]:
    """외부 AI API POST /ai/recommend 호출."""
    return _request_ai(
        "POST",
        "/ai/recommend",
        json_body={"label": label, "photos": photos, "top_n": top_n},
    )


# ──────────────────────────────────────────────
# AI 응답 <-> DB 변환 및 저장 헬퍼
# ──────────────────────────────────────────────

def _dedupe_remote_keywords(raw_keywords: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    AI API 키워드 응답 리스트를 DB keywords.name_ko(UNIQUE) 기준으로 중복 병합한다.
    - 같은 한국어(ko)가 여러 번 올 경우 user 출처와 비-user 영문 label, 높은 score를 우선한다.
    """
    merged: Dict[str, Dict[str, Any]] = {}
    for item in raw_keywords:
        ko = str(item.get("ko") or item.get("label") or "").strip()
        if not ko:
            continue
        label = str(item.get("label") or ko).strip()
        source = "user" if item.get("source") == "user" else "ai"
        raw_score = item.get("score")
        score = float(raw_score) if raw_score is not None else 1.0
        score = max(0.0, min(1.0, score))

        candidate = {
            "label": label,
            "ko": ko,
            "score": score,
            "source": source,
            "is_dict_label": not label.startswith("user:"),
        }
        prev = merged.get(ko)
        if prev is None:
            merged[ko] = candidate
            continue

        # user 출처 우선 -> 사전 매칭 label 우선 -> 높은 score 우선
        prev_rank = (1 if prev["source"] == "user" else 0, 1 if prev["is_dict_label"] else 0, prev["score"])
        cand_rank = (1 if candidate["source"] == "user" else 0, 1 if candidate["is_dict_label"] else 0, candidate["score"])
        if cand_rank > prev_rank:
            merged[ko] = candidate

    return list(merged.values())


def save_remote_keywords_to_db(
    cursor: pyodbc.Cursor,
    photo_id: int,
    raw_keywords: Iterable[Dict[str, Any]],
    replace_all: bool = False,
    replace_ai_only: bool = True,
) -> List[KeywordScore]:
    """외부 AI API의 키워드 목록을 DB keywords / photo_keywords 테이블에 저장한다."""
    if replace_all:
        cursor.execute("DELETE FROM dbo.photo_keywords WHERE photo_id = ?", photo_id)
    elif replace_ai_only:
        cursor.execute(
            "DELETE FROM dbo.photo_keywords WHERE photo_id = ? AND source = 'ai'",
            photo_id,
        )

    for item in _dedupe_remote_keywords(raw_keywords):
        kw_id = upsert_keyword(
            cursor=cursor,
            name_ko=item["ko"],
            category="general",
            prompts_en=item["label"],
        )
        cursor.execute(
            "MERGE dbo.photo_keywords AS target "
            "USING (SELECT ? AS photo_id, ? AS keyword_id) AS src "
            "ON target.photo_id = src.photo_id AND target.keyword_id = src.keyword_id "
            "WHEN MATCHED THEN UPDATE SET score = ?, source = ? "
            "WHEN NOT MATCHED THEN INSERT (photo_id, keyword_id, score, source) "
            "VALUES (?, ?, ?, ?);",
            photo_id,
            kw_id,
            item["score"],
            item["source"],
            photo_id,
            kw_id,
            item["score"],
            item["source"],
        )

    return get_photo_keywords(cursor, photo_id)


def _fetch_photos_for_ai(
    cursor: pyodbc.Cursor,
    user_id: int,
) -> Tuple[List[Dict[str, Any]], Dict[int, Tuple[str, Optional[str], Optional[str], Optional[str]]]]:
    """
    DB에서 임베딩이 있는 사진들과 키워드를 조회해 AI API의 Photo 객체 리스트로 변환한다.
    반환: (ai_photos_payload, photo_meta_map)
    """
    if user_id is None:
        raise HTTPException(status_code=401, detail="로그인이 필요합니다.")
    cursor.execute(
        "SELECT id, blob_path, thumb_path, blob_url, thumb_url, embedding "
        "FROM dbo.photos WHERE user_id = ? AND embedding IS NOT NULL ORDER BY id ASC",
        user_id,
    )
    rows = cursor.fetchall()
    if not rows:
        return [], {}

    photo_ids = [int(r[0]) for r in rows]
    placeholders = ",".join("?" for _ in photo_ids)
    cursor.execute(
        f"SELECT pk.photo_id, k.name_ko, k.prompts_en, pk.score, pk.source "
        f"FROM dbo.photo_keywords pk "
        f"JOIN dbo.keywords k ON k.id = pk.keyword_id "
        f"WHERE pk.photo_id IN ({placeholders}) "
        f"ORDER BY pk.score DESC, k.id ASC",
        *photo_ids,
    )
    kw_by_photo: Dict[int, List[Dict[str, Any]]] = {pid: [] for pid in photo_ids}
    for pid, name_ko, prompts_en, score, source in cursor.fetchall():
        label = (prompts_en or "").strip()
        if not label:
            label = f"user:{name_ko}" if source == "user" else name_ko
        kw_by_photo[int(pid)].append(
            {
                "label": label,
                "ko": name_ko,
                "score": float(score) if score is not None else None,
                "source": source,
            }
        )

    payload: List[Dict[str, Any]] = []
    meta_map: Dict[int, Tuple[str, Optional[str], Optional[str], Optional[str]]] = {}
    for r in rows:
        pid = int(r[0])
        vec = unpack_vector(r[5])
        if not vec:
            continue
        meta_map[pid] = (r[1], r[2], r[3], r[4])
        payload.append(
            {
                "id": pid,
                "file": r[1],
                "embedding": vec,
                "keywords": kw_by_photo.get(pid, []),
            }
        )
    return payload, meta_map


def _save_ai_edges_to_db(
    cursor: pyodbc.Cursor,
    raw_edges: List[Dict[str, Any]],
    valid_photo_ids: Optional[set[int]] = None,
) -> int:
    """AI API가 반환한 edges 리스트를 dbo.edges에 양방향 저장한다."""
    best_weights: Dict[Tuple[int, int], float] = {}
    for edge in raw_edges:
        try:
            src = int(edge["source"])
            dst = int(edge["target"])
            weight = round(float(edge["weight"]), 6)
        except (KeyError, TypeError, ValueError):
            continue
        if src == dst:
            continue
        if valid_photo_ids is not None and (src not in valid_photo_ids or dst not in valid_photo_ids):
            continue
        pair = (min(src, dst), max(src, dst))
        if pair not in best_weights or weight > best_weights[pair]:
            best_weights[pair] = weight

    count = 0
    for (src, dst), weight in best_weights.items():
        for a, b in ((src, dst), (dst, src)):
            cursor.execute(
                "MERGE dbo.edges AS target "
                "USING (SELECT ? AS src_id, ? AS dst_id) AS src "
                "ON target.src_id = src.src_id AND target.dst_id = src.dst_id "
                "WHEN MATCHED THEN UPDATE SET weight = ? "
                "WHEN NOT MATCHED THEN INSERT (src_id, dst_id, weight) VALUES (?, ?, ?);",
                a,
                b,
                weight,
                a,
                b,
                weight,
            )
        count += 1
    return count


# ──────────────────────────────────────────────
# 엔드포인트 연결 서비스 로직
# ──────────────────────────────────────────────

async def analyze_photo_via_ai(
    photo_id: int,
    user_id: int,
    keywords: str = "",
    file: Optional[UploadFile] = None,
    recompute_edges: bool = True,
) -> RemoteAIAnalyzeResponse:
    """
    기존 DB 사진에 대해 외부 AI API(/ai/upload)에 실제 요청을 보내
    유해성 검사, 임베딩, 키워드, 추천을 받아오고 DB와 엣지를 갱신한다.
    """
    with get_db(commit=False) as cursor:
        cursor.execute(
            "SELECT id, blob_path, blob_url, nickname FROM dbo.photos WHERE id = ? AND user_id = ?",
            photo_id,
            user_id,
        )
        row = cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="분석 대상 사진을 찾을 수 없습니다.")
        blob_path, blob_url, nickname = row[1], row[2], row[3]

    if file is not None:
        image_bytes, ext, content_type, _ = await validate_and_read_upload(file)
        filename = file.filename or f"photo_{photo_id}{ext}"
    else:
        image_bytes = download_photo_bytes(blob_path=blob_path, blob_url=blob_url)
        filename = blob_path.split("/")[-1] or f"photo_{photo_id}.jpg"
        content_type = "image/png" if filename.lower().endswith(".png") else "image/jpeg"

    ai_result = call_ai_upload(
        file_bytes=image_bytes,
        filename=filename,
        content_type=content_type,
        keywords=keywords,
    )

    embedding: List[float] = ai_result.get("embedding", [])
    if not embedding:
        raise HTTPException(status_code=502, detail="AI 서비스가 유효한 임베딩을 반환하지 않았습니다.")
    emb_bytes = pack_vector(embedding)

    raw_keywords = ai_result.get("keywords", [])
    with get_db(commit=True) as cursor:
        cursor.execute(
            "UPDATE dbo.photos SET embedding = ?, is_analyzed = 1 WHERE id = ? AND user_id = ?",
            emb_bytes,
            photo_id,
            user_id,
        )
        saved_keywords = save_remote_keywords_to_db(
            cursor=cursor,
            photo_id=photo_id,
            raw_keywords=raw_keywords,
            replace_all=False,
            replace_ai_only=True,
        )

    edges_updated = 0
    if recompute_edges:
        sync_res = sync_photo_edges_via_ai(photo_id=photo_id, user_id=user_id)
        edges_updated = sync_res.edges_updated

    safety_raw = ai_result.get("safety")
    safety = AISafetyResult(**safety_raw) if isinstance(safety_raw, dict) else None

    raw_suggestions = ai_result.get("suggestions") or {}
    suggestions = {
        k: [AIKeywordSuggestion(**item) for item in v]
        for k, v in raw_suggestions.items()
        if isinstance(v, list)
    }

    return RemoteAIAnalyzeResponse(
        message="외부 AI 분석 및 DB 저장 완료",
        photo_id=photo_id,
        safety=safety,
        embedding_dim=len(embedding),
        saved_keywords=saved_keywords,
        suggestions=suggestions,
        edges_updated=edges_updated,
        seconds=ai_result.get("seconds"),
    )


def apply_keywords_via_ai(photo_id: int, user_id: int, body: AIKeywordsApplyRequest) -> AIKeywordsApplyResponse:
    """현재 사진의 키워드를 바탕으로 외부 AI API(/ai/keywords/apply)를 호출해 키워드를 갱신한다."""
    with get_db(commit=False) as cursor:
        cursor.execute("SELECT id FROM dbo.photos WHERE id = ? AND user_id = ?", photo_id, user_id)
        row = cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="사진을 찾을 수 없습니다.")

        cursor.execute(
            "SELECT k.name_ko, k.prompts_en, pk.score, pk.source "
            "FROM dbo.photo_keywords pk "
            "JOIN dbo.keywords k ON k.id = pk.keyword_id "
            "WHERE pk.photo_id = ? "
            "ORDER BY pk.score DESC, k.id ASC",
            photo_id,
        )
        current_ai_keywords: List[Dict[str, Any]] = []
        for name_ko, prompts_en, score, source in cursor.fetchall():
            label = (prompts_en or "").strip() or (
                f"user:{name_ko}" if source == "user" else name_ko
            )
            current_ai_keywords.append(
                {
                    "label": label,
                    "ko": name_ko,
                    "score": float(score) if score is not None else None,
                    "source": source,
                }
            )

    updated_raw_keywords = call_ai_keywords_apply(
        keywords=current_ai_keywords,
        add=body.add,
        accept=body.accept,
        remove=body.remove,
    )

    with get_db(commit=True) as cursor:
        saved_keywords = save_remote_keywords_to_db(
            cursor=cursor,
            photo_id=photo_id,
            raw_keywords=updated_raw_keywords,
            replace_all=True,
        )

    edges_updated = 0
    if body.recompute_edges:
        sync_res = sync_photo_edges_via_ai(photo_id=photo_id, user_id=user_id)
        edges_updated = sync_res.edges_updated

    return AIKeywordsApplyResponse(
        message="AI 키워드 적용 및 저장 완료",
        photo_id=photo_id,
        saved_keywords=saved_keywords,
        edges_updated=edges_updated,
    )


def sync_photo_edges_via_ai(
    photo_id: int,
    user_id: int,
) -> AIEdgesSyncResponse:
    """DB의 분석된 사진들을 외부 AI API(/ai/edges)에 전달해 대상 사진의 연결 관계를 계산/저장한다."""
    with get_db(commit=False) as cursor:
        cursor.execute(
            "SELECT id, embedding FROM dbo.photos WHERE id = ? AND user_id = ?",
            photo_id,
            user_id,
        )
        target_row = cursor.fetchone()
        if not target_row:
            raise HTTPException(status_code=404, detail="사진을 찾을 수 없습니다.")
        if target_row[1] is None:
            raise HTTPException(
                status_code=400,
                detail="임베딩이 없는 사진입니다. 먼저 AI 분석을 수행하세요.",
            )
        ai_photos, _ = _fetch_photos_for_ai(cursor, user_id=user_id)

    if len(ai_photos) < 2:
        with get_db(commit=True) as cursor:
            cursor.execute(
                "DELETE e FROM dbo.edges e "
                "JOIN dbo.photos ps ON ps.id = e.src_id "
                "JOIN dbo.photos pd ON pd.id = e.dst_id "
                "WHERE (e.src_id = ? OR e.dst_id = ?) "
                "AND ps.user_id = ? AND pd.user_id = ?",
                photo_id, photo_id, user_id, user_id,
            )
        return AIEdgesSyncResponse(
            message="비교할 다른 분석 사진이 없어 0건으로 갱신되었습니다.",
            target_id=photo_id,
            edges_updated=0,
            edges=[],
        )

    raw_edges = call_ai_edges(target_id=photo_id, photos=ai_photos)
    valid_ids = {int(p["id"]) for p in ai_photos}

    with get_db(commit=True) as cursor:
        cursor.execute(
            "DELETE e FROM dbo.edges e "
            "JOIN dbo.photos ps ON ps.id = e.src_id "
            "JOIN dbo.photos pd ON pd.id = e.dst_id "
            "WHERE (e.src_id = ? OR e.dst_id = ?) "
            "AND ps.user_id = ? AND pd.user_id = ?",
            photo_id, photo_id, user_id, user_id,
        )
        edges_updated = _save_ai_edges_to_db(cursor, raw_edges, valid_photo_ids=valid_ids)

    parsed_edges = [
        AIEdgeDetail(
            source=int(e["source"]),
            target=int(e["target"]),
            type=str(e.get("type", "similarity")),
            weight=float(e["weight"]),
            shared=[str(s) for s in (e.get("shared") or [])],
        )
        for e in raw_edges
        if "source" in e and "target" in e and "weight" in e
        and int(e["source"]) in valid_ids and int(e["target"]) in valid_ids
    ]

    return AIEdgesSyncResponse(
        message="AI 사진 연결 계산 및 저장 완료",
        target_id=photo_id,
        edges_updated=edges_updated,
        edges=parsed_edges,
    )


def recompute_graph_via_ai(user_id: int) -> AIGraphRecomputeResponse:
    """로그인 사용자의 분석된 사진만 외부 AI API에 전달해 그래프 연결을 재계산한다."""
    if user_id is None:
        raise HTTPException(status_code=401, detail="로그인이 필요합니다.")

    with get_db(commit=False) as cursor:
        ai_photos, _ = _fetch_photos_for_ai(cursor, user_id=user_id)

    if len(ai_photos) < 2:
        return AIGraphRecomputeResponse(
            message="그래프를 계산할 분석된 사진이 2장 미만입니다.",
            photos_count=len(ai_photos),
            edges_updated=0,
            keyword_edges=0,
        )

    # AI 서버에 전달하는 데이터 확인
    logger.info("========== AI GRAPH RECOMPUTE ==========")
    logger.info("전달 사진 수: %d", len(ai_photos))

    for photo in ai_photos:
        logger.info(
            "사진 ID: %s | 임베딩 차원: %d | 키워드: %s",
            photo["id"],
            len(photo.get("embedding", [])),
            [kw.get("label") for kw in photo.get("keywords", [])],
        )

    # AI 서버 호출
    data = call_ai_graph(ai_photos)

    # AI 서버 원본 응답 확인
    logger.info("AI 서버 응답 전체: %s", data)
    logger.info("AI 서버 응답 키: %s", list(data.keys()))

    raw_edges = data.get("edges", [])
    meta = data.get("meta") or {}

    logger.info("AI 반환 edges 타입: %s", type(raw_edges).__name__)
    logger.info("AI 반환 edges 개수: %d", len(raw_edges) if isinstance(raw_edges, list) else -1)
    logger.info("AI 반환 edges 샘플: %s", raw_edges[:5] if isinstance(raw_edges, list) else raw_edges)
    logger.info("AI 반환 meta: %s", meta)

    if not isinstance(raw_edges, list):
        logger.error("AI 서버 edges 응답이 리스트 형식이 아닙니다.")
        raw_edges = []

    valid_ids = sorted(int(p["id"]) for p in ai_photos)

    with get_db(commit=True) as cursor:
        placeholders = ",".join("?" for _ in valid_ids)

        cursor.execute(
            f"DELETE e FROM dbo.edges e "
            f"JOIN dbo.photos ps ON ps.id = e.src_id "
            f"JOIN dbo.photos pd ON pd.id = e.dst_id "
            f"WHERE e.src_id IN ({placeholders}) AND e.dst_id IN ({placeholders}) "
            "AND ps.user_id = ? AND pd.user_id = ?",
            *(valid_ids + valid_ids),
            user_id,
            user_id,
        )

        edges_updated = _save_ai_edges_to_db(
            cursor,
            raw_edges,
            valid_photo_ids=set(valid_ids),
        )

    logger.info("DB 저장된 연결 쌍 수: %d", edges_updated)
    logger.info("========================================")

    return AIGraphRecomputeResponse(
        message="AI 전체 그래프 연결 재계산 완료",
        photos_count=len(ai_photos),
        edges_updated=edges_updated,
        keyword_edges=int(meta.get("keyword_edges", 0)),
    )


def recommend_photos_via_ai(body: AIRecommendRequest, user_id: int) -> AIRecommendResponse:
    """외부 AI API(/ai/recommend)를 호출해 전시장용 추천 사진을 조회한다."""
    with get_db(commit=False) as cursor:
        ai_photos, meta_map = _fetch_photos_for_ai(cursor, user_id=user_id)

        # 사용자가 한국어 키워드를 넘긴 경우 DB keywords.prompts_en(영문 label)으로 보정 시도
        target_label = body.label.strip()
        if not target_label.startswith("user:"):
            cursor.execute(
                "SELECT prompts_en FROM dbo.keywords WHERE name_ko = ?",
                target_label,
            )
            kw_row = cursor.fetchone()
            if kw_row and kw_row[0]:
                target_label = str(kw_row[0]).strip()

    if not ai_photos:
        return AIRecommendResponse(label=target_label, photos=[])

    data = call_ai_recommend(label=target_label, photos=ai_photos, top_n=body.top_n)
    recommended: List[AIRecommendedPhoto] = []
    for item in data.get("photos", []):
        try:
            pid = int(item["id"])
            score = float(item["score"])
        except (KeyError, TypeError, ValueError):
            continue
        meta = meta_map.get(pid)
        if not meta:
            continue
        blob_path, thumb_path, blob_url, thumb_url = meta
        recommended.append(
            AIRecommendedPhoto(
                id=pid,
                blob_path=blob_path,
                thumb_path=thumb_path,
                blob_url=blob_url,
                thumb_url=thumb_url,
                score=score,
            )
        )

    return AIRecommendResponse(
        label=str(data.get("label", target_label)),
        photos=recommended,
    )


# ──────────────────────────────────────────────
# 기존 수동 AI 분석 결과 수신 및 키워드 조회 (역할 유지)
# ──────────────────────────────────────────────

def process_ai_analysis(body: AIAnalysisRequest, user_id: int) -> AIAnalysisResponse:
    """AI 모델이 전달한 이미지 임베딩 및 추출 키워드를 저장하고 유사도 엣지를 갱신한다."""
    embedding_saved = False
    has_embedding_in_db = False

    # 동일 요청 내 중복 name_ko가 전달된 경우 최고 점수 기준으로 병합
    deduped_keywords: Dict[str, AIKeywordInput] = {}
    for item in body.keywords:
        existing = deduped_keywords.get(item.name_ko)
        if existing is None or item.score > existing.score:
            deduped_keywords[item.name_ko] = item

    with get_db(commit=True) as cursor:
        cursor.execute(
            "SELECT id, embedding FROM dbo.photos WHERE id = ? AND user_id = ?",
            body.photo_id,
            user_id,
        )
        photo_row = cursor.fetchone()
        if not photo_row:
            raise HTTPException(status_code=404, detail="분석 대상 사진을 찾을 수 없습니다.")

        has_embedding_in_db = photo_row[1] is not None

        if body.embedding is not None:
            if len(body.embedding) == 0:
                raise HTTPException(status_code=400, detail="임베딩 벡터가 비어 있습니다.")
            emb_bytes = pack_vector(body.embedding)
            cursor.execute(
                "UPDATE dbo.photos SET embedding = ?, is_analyzed = 1 WHERE id = ? AND user_id = ?",
                emb_bytes,
                body.photo_id,
                user_id,
            )
            embedding_saved = True
            has_embedding_in_db = True
        else:
            cursor.execute(
                "UPDATE dbo.photos SET is_analyzed = 1 WHERE id = ? AND user_id = ?",
                body.photo_id,
                user_id,
            )

        if body.replace_ai_keywords:
            cursor.execute(
                "DELETE FROM dbo.photo_keywords WHERE photo_id = ? AND source = 'ai'",
                body.photo_id,
            )

        for kw in deduped_keywords.values():
            keyword_id = upsert_keyword(
                cursor=cursor,
                name_ko=kw.name_ko,
                category=kw.category,
                prompts_en=kw.prompts_en,
                vector=kw.vector,
            )
            cursor.execute(
                "MERGE dbo.photo_keywords AS target "
                "USING (SELECT ? AS photo_id, ? AS keyword_id) AS src "
                "ON target.photo_id = src.photo_id AND target.keyword_id = src.keyword_id "
                "WHEN MATCHED THEN UPDATE SET score = ?, source = 'ai' "
                "WHEN NOT MATCHED THEN INSERT (photo_id, keyword_id, score, source) "
                "VALUES (?, ?, ?, 'ai');",
                body.photo_id,
                keyword_id,
                kw.score,
                body.photo_id,
                keyword_id,
                kw.score,
            )

        saved_keywords = get_photo_keywords(cursor, body.photo_id)

    edges_updated = 0
    if body.recompute_edges and has_embedding_in_db:
        edges_updated = recompute_photo_edges(
            photo_id=body.photo_id,
            similarity_threshold=body.similarity_threshold,
            top_k=body.top_k,
            user_id=user_id,
        )

    return AIAnalysisResponse(
        message="AI 분석 결과 저장 완료",
        photo_id=body.photo_id,
        embedding_saved=embedding_saved,
        saved_keywords=saved_keywords,
        edges_updated=edges_updated,
    )


def list_keywords(category: Optional[str] = None) -> List[KeywordOut]:
    """등록된 전체 키워드 목록을 조회한다."""
    with get_db(commit=False) as cursor:
        if category and category.strip():
            cursor.execute(
                "SELECT id, category, name_ko, prompts_en "
                "FROM dbo.keywords WHERE category = ? ORDER BY id ASC",
                category.strip(),
            )
        else:
            cursor.execute(
                "SELECT id, category, name_ko, prompts_en FROM dbo.keywords ORDER BY id ASC"
            )
        return [
            KeywordOut(id=int(r[0]), category=r[1], name_ko=r[2], prompts_en=r[3])
            for r in cursor.fetchall()
        ]
