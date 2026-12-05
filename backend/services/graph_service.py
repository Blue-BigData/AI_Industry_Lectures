"""
services/graph_service.py – 그래프 데이터 조회, 코사인 유사도 계산 및 엣지 관리
"""

from __future__ import annotations

import math
import struct
from typing import Dict, List, Optional, Sequence, Tuple

from fastapi import HTTPException

from database import get_db
from schemas.ai import EdgeInput
from schemas.graph import (
    GraphEdge,
    GraphNode,
    GraphOut,
    KeywordGraphOut,
    KeywordNode,
    PhotoKeywordEdge,
    RelatedPhoto,
)
from schemas.photo import KeywordScore

from services.storage_service import get_photo_sas_urls

def _attach_graph_sas_urls(photo):
    """그래프 사진 노드에 SAS URL을 적용한다."""
    blob_url, thumb_url = get_photo_sas_urls(
        photo.blob_path,
        photo.thumb_path,
    )

    return photo.model_copy(
        update={
            "blob_url": blob_url,
            "thumb_url": thumb_url,
        }
    )

def pack_vector(vector: Sequence[float]) -> bytes:
    """float 리스트를 little-endian float32 바이너리로 직렬화한다."""
    return struct.pack(f"<{len(vector)}f", *[float(x) for x in vector])


def unpack_vector(raw: Optional[bytes]) -> Optional[List[float]]:
    """VARBINARY(MAX) 데이터를 float 리스트로 역직렬화한다."""
    if not raw:
        return None
    data = bytes(raw)
    if len(data) == 0 or len(data) % 4 != 0:
        return None
    count = len(data) // 4
    return list(struct.unpack(f"<{count}f", data))


def cosine_similarity(vec_a: Sequence[float], vec_b: Sequence[float]) -> float:
    """두 벡터 간 코사인 유사도(-1.0~1.0)를 계산한다."""
    if len(vec_a) != len(vec_b) or not vec_a:
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def recompute_photo_edges(
    photo_id: int,
    user_id: int,
    similarity_threshold: float = 0.5,
    top_k: int = 10,
) -> int:
    """로그인 사용자가 소유한 사진끼리만 코사인 유사도 엣지를 갱신한다."""
    if user_id is None:
        raise HTTPException(status_code=401, detail="로그인이 필요합니다.")

    with get_db(commit=True) as cursor:
        cursor.execute(
            "SELECT embedding FROM dbo.photos WHERE id = ? AND user_id = ?",
            photo_id,
            user_id,
        )
        target_row = cursor.fetchone()
        if not target_row or not target_row[0]:
            return 0

        target_vec = unpack_vector(target_row[0])
        if not target_vec:
            return 0

        cursor.execute(
            "SELECT id, embedding FROM dbo.photos "
            "WHERE id <> ? AND user_id = ? AND embedding IS NOT NULL",
            photo_id,
            user_id,
        )
        candidates = cursor.fetchall()

        scored: List[Tuple[int, float]] = []
        for other_id, raw_emb in candidates:
            other_vec = unpack_vector(raw_emb)
            if not other_vec or len(other_vec) != len(target_vec):
                continue
            sim = cosine_similarity(target_vec, other_vec)
            if sim >= similarity_threshold:
                scored.append((int(other_id), round(float(sim), 6)))

        scored.sort(key=lambda item: item[1], reverse=True)
        top_matches = scored[:top_k]

        # 기존 해당 사진과 연결된 엣지 초기화 후 재삽입
        cursor.execute(
            "DELETE e FROM dbo.edges e "
            "JOIN dbo.photos ps ON ps.id = e.src_id "
            "JOIN dbo.photos pd ON pd.id = e.dst_id "
            "WHERE (e.src_id = ? OR e.dst_id = ?) "
            "AND ps.user_id = ? AND pd.user_id = ?",
            photo_id,
            photo_id,
            user_id,
            user_id,
        )

        updated = 0
        for other_id, weight in top_matches:
            cursor.execute(
                "INSERT INTO dbo.edges (src_id, dst_id, weight) VALUES (?, ?, ?)",
                photo_id,
                other_id,
                weight,
            )
            cursor.execute(
                "INSERT INTO dbo.edges (src_id, dst_id, weight) VALUES (?, ?, ?)",
                other_id,
                photo_id,
                weight,
            )
            updated += 1

        return updated


def upsert_edges_batch(edges: List[EdgeInput], user_id: int, bidirectional: bool = True) -> int:
    """전달받은 사진 간 유사도 엣지 목록을 edges 테이블에 저장/갱신한다."""
    for edge in edges:
        if edge.src_id == edge.dst_id:
            raise HTTPException(
                status_code=400,
                detail=f"자기 자신과의 연결은 허용되지 않습니다 (photo_id={edge.src_id}).",
            )

    photo_ids = sorted({e.src_id for e in edges} | {e.dst_id for e in edges})
    with get_db(commit=True) as cursor:
        placeholders = ",".join("?" for _ in photo_ids)
        cursor.execute(
            f"SELECT id FROM dbo.photos WHERE id IN ({placeholders}) AND user_id = ?",
            *photo_ids,
            user_id,
        )
        existing = {int(r[0]) for r in cursor.fetchall()}
        missing = [pid for pid in photo_ids if pid not in existing]
        if missing:
            raise HTTPException(
                status_code=404,
                detail=f"존재하지 않는 사진 ID가 포함되어 있습니다: {missing}",
            )

        count = 0
        for edge in edges:
            pairs = [(edge.src_id, edge.dst_id)]
            if bidirectional:
                pairs.append((edge.dst_id, edge.src_id))
            for src, dst in pairs:
                cursor.execute(
                    "MERGE dbo.edges AS target "
                    "USING (SELECT ? AS src_id, ? AS dst_id) AS src "
                    "ON target.src_id = src.src_id AND target.dst_id = src.dst_id "
                    "WHEN MATCHED THEN UPDATE SET weight = ? "
                    "WHEN NOT MATCHED THEN INSERT (src_id, dst_id, weight) VALUES (?, ?, ?);",
                    src,
                    dst,
                    edge.weight,
                    src,
                    dst,
                    edge.weight,
                )
                count += 1
        return count


def get_full_graph(
    user_id: int,
    keyword: Optional[str] = None,
    min_weight: float = 0.0,
    include_keywords: bool = True,
) -> GraphOut:
    """전체(또는 특정 키워드 필터링된) 사진 노드, 키워드 노드 및 연결 관계를 조회한다."""
    with get_db(commit=False) as cursor:
        if keyword and keyword.strip():
            clean_kw = keyword.strip()
            cursor.execute(
                "SELECT DISTINCT p.id, p.blob_path, p.thumb_path, p.blob_url, p.thumb_url, p.nickname, p.created_at "
                "FROM dbo.photos p "
                "JOIN dbo.photo_keywords pk ON pk.photo_id = p.id "
                "JOIN dbo.keywords k ON k.id = pk.keyword_id "
                "WHERE k.name_ko = ? AND p.user_id = ? "
                "ORDER BY p.created_at DESC",
                clean_kw,
                user_id,
            )
        else:
            cursor.execute(
                "SELECT id, blob_path, thumb_path, blob_url, thumb_url, nickname, created_at "
                "FROM dbo.photos WHERE user_id = ? ORDER BY created_at DESC",
                user_id,
            )
        photo_rows = cursor.fetchall()

        if not photo_rows:
            return GraphOut()

        photo_ids = [int(r[0]) for r in photo_rows]
        photo_id_set = set(photo_ids)
        placeholders = ",".join("?" for _ in photo_ids)

        # 사진별 키워드 연결 조회
        cursor.execute(
            f"SELECT pk.photo_id, k.id, k.name_ko, k.category, pk.score, pk.source "
            f"FROM dbo.photo_keywords pk "
            f"JOIN dbo.keywords k ON k.id = pk.keyword_id "
            f"WHERE pk.photo_id IN ({placeholders}) "
            f"ORDER BY pk.score DESC",
            *photo_ids,
        )
        pk_rows = cursor.fetchall()

        keywords_by_photo: Dict[int, List[KeywordScore]] = {pid: [] for pid in photo_ids}
        photo_keyword_edges: List[PhotoKeywordEdge] = []
        keyword_counts: Dict[int, Tuple[str, str, int]] = {}

        for pid, kid, name_ko, category, score, source in pk_rows:
            pid_int = int(pid)
            kid_int = int(kid)
            keywords_by_photo[pid_int].append(
                KeywordScore(
                    keyword_id=kid_int,
                    name_ko=name_ko,
                    category=category,
                    score=float(score),
                    source=source,
                )
            )
            photo_keyword_edges.append(
                PhotoKeywordEdge(
                    photo_id=pid_int,
                    keyword_id=kid_int,
                    score=float(score),
                    source=source,
                )
            )
            if kid_int in keyword_counts:
                prev_name, prev_cat, prev_cnt = keyword_counts[kid_int]
                keyword_counts[kid_int] = (prev_name, prev_cat, prev_cnt + 1)
            else:
                keyword_counts[kid_int] = (name_ko, category, 1)

        nodes = [
            _attach_graph_sas_urls(
                GraphNode(
                    id=int(r[0]),
                    blob_path=r[1],
                    thumb_path=r[2],
                    blob_url=r[3],
                    thumb_url=r[4],
                    nickname=r[5],
                    created_at=r[6],
                    keywords=keywords_by_photo.get(int(r[0]), []),
                )
            )
            for r in photo_rows
        ]

        # 사진 간 엣지 조회
        cursor.execute(
            "SELECT e.src_id, e.dst_id, e.weight FROM dbo.edges e "
            "JOIN dbo.photos ps ON ps.id = e.src_id "
            "JOIN dbo.photos pd ON pd.id = e.dst_id "
            "WHERE e.weight >= ? AND ps.user_id = ? AND pd.user_id = ? "
            "ORDER BY e.weight DESC",
            min_weight,
            user_id,
            user_id,
        )
        edges = [
            GraphEdge(src_id=int(r[0]), dst_id=int(r[1]), weight=float(r[2]))
            for r in cursor.fetchall()
            if int(r[0]) in photo_id_set and int(r[1]) in photo_id_set
        ]

        keyword_nodes: List[KeywordNode] = []
        if include_keywords:
            if keyword and keyword.strip():
                keyword_nodes = [
                    KeywordNode(id=kid, name_ko=info[0], category=info[1], photo_count=info[2])
                    for kid, info in keyword_counts.items()
                ]
            else:
                cursor.execute(
                    "SELECT k.id, k.name_ko, k.category, COUNT(pk.photo_id) AS photo_count "
                    "FROM dbo.keywords k "
                    "JOIN dbo.photo_keywords pk ON pk.keyword_id = k.id "
                    "JOIN dbo.photos p ON p.id = pk.photo_id AND p.user_id = ? "
                    "GROUP BY k.id, k.name_ko, k.category "
                    "ORDER BY photo_count DESC, k.id ASC",
                    user_id,
                )
                keyword_nodes = [
                    KeywordNode(
                        id=int(r[0]),
                        name_ko=r[1],
                        category=r[2],
                        photo_count=int(r[3]),
                    )
                    for r in cursor.fetchall()
                ]

        return GraphOut(
            nodes=nodes,
            edges=edges,
            keyword_nodes=keyword_nodes,
            photo_keyword_edges=photo_keyword_edges if include_keywords else [],
        )


def get_related_photos(photo_id: int, user_id: int, limit: int = 10) -> List[RelatedPhoto]:
    """특정 사진과 유사도 엣지로 연결된 사진 목록을 가중치 내림차순으로 조회한다."""
    with get_db(commit=False) as cursor:
        cursor.execute("SELECT id FROM dbo.photos WHERE id = ? AND user_id = ?", photo_id, user_id)
        if not cursor.fetchone():
            raise HTTPException(status_code=404, detail="사진을 찾을 수 없습니다.")

        cursor.execute(
            "SELECT p.id, p.blob_path, p.thumb_path, p.blob_url, p.thumb_url, MAX(e.weight) AS max_weight "
            "FROM ("
            "    SELECT dst_id AS related_id, weight FROM dbo.edges WHERE src_id = ? "
            "    UNION ALL "
            "    SELECT src_id AS related_id, weight FROM dbo.edges WHERE dst_id = ? "
            ") e "
            "JOIN dbo.photos p ON p.id = e.related_id AND p.user_id = ? "
            "GROUP BY p.id, p.blob_path, p.thumb_path, p.blob_url, p.thumb_url "
            "ORDER BY max_weight DESC "
            "OFFSET 0 ROWS FETCH NEXT ? ROWS ONLY",
            photo_id,
            photo_id,
            user_id,
            limit,
        )
        rows = cursor.fetchall()
        results = [
            RelatedPhoto(
                id=int(r[0]),
                blob_path=r[1],
                thumb_path=r[2],
                blob_url=r[3],
                thumb_url=r[4],
                weight=float(r[5]),
            )
            for r in rows
        ]

        return [_attach_graph_sas_urls(photo) for photo in results]


def get_keyword_subgraph(keyword_id: int, user_id: int) -> KeywordGraphOut:
    """특정 키워드 ID와 연관된 사진 및 서브그래프를 조회한다."""
    with get_db(commit=False) as cursor:
        cursor.execute(
            "SELECT id, name_ko, category FROM dbo.keywords WHERE id = ?",
            keyword_id,
        )
        kw_row = cursor.fetchone()
        if not kw_row:
            raise HTTPException(status_code=404, detail="키워드를 찾을 수 없습니다.")

        cursor.execute(
            "SELECT p.id, p.blob_path, p.thumb_path, p.blob_url, p.thumb_url, p.nickname, p.created_at "
            "FROM dbo.photo_keywords pk "
            "JOIN dbo.photos p ON p.id = pk.photo_id "
            "WHERE pk.keyword_id = ? AND p.user_id = ? "
            "ORDER BY pk.score DESC, p.created_at DESC",
            keyword_id,
            user_id,
        )
        photo_rows = cursor.fetchall()
        photo_ids = [int(r[0]) for r in photo_rows]
        photo_id_set = set(photo_ids)

        nodes: List[GraphNode] = []
        edges: List[GraphEdge] = []
        if photo_ids:
            placeholders = ",".join("?" for _ in photo_ids)
            cursor.execute(
                f"SELECT pk.photo_id, k.id, k.name_ko, k.category, pk.score, pk.source "
                f"FROM dbo.photo_keywords pk "
                f"JOIN dbo.keywords k ON k.id = pk.keyword_id "
                f"WHERE pk.photo_id IN ({placeholders}) "
                f"ORDER BY pk.score DESC",
                *photo_ids,
            )
            kw_map: Dict[int, List[KeywordScore]] = {pid: [] for pid in photo_ids}
            for pid, kid, name_ko, cat, score, source in cursor.fetchall():
                kw_map[int(pid)].append(
                    KeywordScore(
                        keyword_id=int(kid),
                        name_ko=name_ko,
                        category=cat,
                        score=float(score),
                        source=source,
                    )
                )

            nodes = [
                _attach_graph_sas_urls(
                    GraphNode(
                        id=int(r[0]),
                        blob_path=r[1],
                        thumb_path=r[2],
                        blob_url=r[3],
                        thumb_url=r[4],
                        nickname=r[5],
                        created_at=r[6],
                        keywords=kw_map.get(int(r[0]), []),
                    )
                )
                for r in photo_rows
            ]

            cursor.execute(
                f"SELECT src_id, dst_id, weight FROM dbo.edges "
                f"WHERE src_id IN ({placeholders}) AND dst_id IN ({placeholders}) "
                f"ORDER BY weight DESC",
                *(photo_ids + photo_ids),
            )
            edges = [
                GraphEdge(src_id=int(r[0]), dst_id=int(r[1]), weight=float(r[2]))
                for r in cursor.fetchall()
                if int(r[0]) in photo_id_set and int(r[1]) in photo_id_set
            ]

        return KeywordGraphOut(
            keyword=KeywordNode(
                id=int(kw_row[0]),
                name_ko=kw_row[1],
                category=kw_row[2],
                photo_count=len(nodes),
            ),
            photos=nodes,
            edges=edges,
        )
