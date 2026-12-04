# Memory Graph Backend API 명세서

- **Base URL**: `http://localhost:8000`
- **Swagger UI**: `http://localhost:8000/docs`
- **ReDoc**: `http://localhost:8000/redoc`

---

## 1. Health & Database API

### `GET /`
- **설명**: 서버 실행 상태 확인
- **응답 (`200 OK`)**:
```json
{
  "status": "ok",
  "project": "Memory Graph",
  "version": "1.0.0"
}
```

### `GET /health`
- **설명**: 서버, Azure SQL Database, Azure Blob Storage 연결 상태 확인
- **응답 (`200 OK`)**:
```json
{
  "server": "ok",
  "database": "connected",
  "blob_storage": "configured"
}
```

### `POST /init-db`
- **설명**: `schema.sql`을 실행하여 8개 테이블 및 인덱스 생성(이미 존재하는 경우 보완)
- **응답 (`200 OK`)**:
```json
{
  "message": "데이터베이스 초기화 완료"
}
```

---

## 2. Photos API (`/api/photos`)

### `POST /api/photos`
- **설명**: 이미지 파일을 업로드하여(AI 서비스 설정 시 유해성 검사 및 임베딩/키워드 자동 분석 선행) Azure Blob Storage에 원본과 썸네일(400x400 JPEG)을 저장하고 DB에 등록
- **Content-Type**: `multipart/form-data`
- **요청 파라미터**:
  - `file` (`UploadFile`, 필수): 이미지 파일 (`jpg`, `jpeg`, `png`, `webp`, `gif`, `bmp`, 최대 20MB)
  - `nickname` (`string`, 선택): 업로더 닉네임
  - `keywords` (`string`, 선택): 쉼표로 구분한 사용자 키워드
  - `auto_analyze` (`boolean`, 기본 `true`): 외부 AI 서비스 연동 시 자동 유해성 검사 및 분석 수행 여부
- **응답 (`201 Created`)**:
```json
{
  "id": 1,
  "blob_path": "originals/7f3b...jpg",
  "thumb_path": "thumbnails/7f3b..._thumb.jpg",
  "blob_url": "https://<account>.blob.core.windows.net/memorygraph-photos/originals/7f3b...jpg",
  "thumb_url": "https://<account>.blob.core.windows.net/memorygraph-photos/thumbnails/7f3b..._thumb.jpg",
  "nickname": "민수",
  "is_analyzed": true,
  "created_at": "2026-12-02T01:20:00",
  "keywords": [...]
}
```
- **오류**: `400` (미지원 확장자/손상된 이미지/빈 파일), `413` (파일 크기 초과), `422` (AI 유해성 검사 차단), `503` (Blob Storage 또는 AI 검사 서비스 불가)

### `POST /api/photos/register`
- **설명**: 이미 저장된 Blob 경로 메타데이터를 DB에 직접 등록 (JSON 방식)
- **요청 본문 (`application/json`)**:
```json
{
  "blob_path": "originals/sample.jpg",
  "thumb_path": "thumbnails/sample_thumb.jpg",
  "blob_url": "https://...",
  "thumb_url": "https://...",
  "nickname": "민수"
}
```
- **응답 (`201 Created`)**: `PhotoOut`

### `GET /api/photos`
- **설명**: 사진 목록 조회 (최신순, 키워드/닉네임 필터 지원)
- **쿼리 파라미터**:
  - `skip` (int, 기본 `0`)
  - `limit` (int, 기본 `20`, 최대 `100`)
  - `keyword` (string, 선택): 특정 한국어 키워드로 필터링
  - `nickname` (string, 선택): 업로더 닉네임 필터링
- **응답 (`200 OK`)**: `List[PhotoDetail]`

### `GET /api/photos/{photoId}`
- **설명**: 사진 상세 조회 (연결된 키워드 목록 포함)
- **응답 (`200 OK`)**:
```json
{
  "id": 1,
  "blob_path": "originals/sample.jpg",
  "thumb_path": "thumbnails/sample_thumb.jpg",
  "blob_url": "https://...",
  "thumb_url": "https://...",
  "nickname": "민수",
  "is_analyzed": true,
  "created_at": "2026-12-02T01:20:00",
  "keywords": [
    {
      "keyword_id": 3,
      "name_ko": "바다",
      "category": "자연",
      "score": 0.94,
      "source": "ai"
    }
  ]
}
```
- **오류**: `404` (사진 없음)

### `DELETE /api/photos/{photoId}`
- **설명**: 사진 및 연관된 그래프 엣지/키워드/전시장 매핑과 Blob Storage 파일 삭제
- **응답 (`200 OK`)**: `{"message": "삭제 완료"}`
- **오류**: `404` (사진 없음)

### `PATCH /api/photos/{photoId}/keywords`
- **설명**: 사진의 키워드 점수 수정 또는 사용자 키워드 추가 (`keyword_id` 또는 `name_ko` 기반 중복 방지)
- **요청 본문**:
```json
{
  "keywords": [
    {
      "name_ko": "여름휴가",
      "category": "추억",
      "score": 1.0,
      "source": "user"
    }
  ],
  "replace_user_keywords": false
}
```
- **응답 (`200 OK`)**:
```json
{
  "message": "키워드 수정 완료",
  "photo_id": 1,
  "keywords": [...]
}
```

### `DELETE /api/photos/{photoId}/keywords/{keywordId}`
- **설명**: 특정 사진에서 지정한 키워드 연결 제거
- **응답 (`200 OK`)**: `{"message": "키워드 연결 삭제 완료"}`

---

## 3. AI 분석 결과 연동 API (`/api/ai`)

> 배포된 외부 AI 서비스(`AI_SERVICE_URL`) 연동 시 모든 요청에 `X-API-Key: <AI_SERVICE_KEY>` 헤더를 포함하여 호출합니다.

### `GET /api/ai/health`
- **설명**: 배포된 AI API의 `/health` 상태를 확인
- **응답 (`200 OK`)**: `{"status": "ok", "model": "google/siglip2-base-patch16-224", "loaded": true}`

### `GET /api/ai/keywords/resolve`
- **설명**: 외부 AI API `GET /ai/keywords/resolve`를 호출해 사용자 키워드 미리보기 및 추천 목록 반환
- **쿼리 파라미터**: `text` (string, 필수)

### `POST /api/ai/photos/{photoId}/analyze`
- **설명**: DB(또는 업로드 파일) 사진을 외부 AI API `POST /ai/upload`로 전송해 유해성 검사, 768차원 임베딩, AI/사용자 키워드 및 추천을 받아 DB(`photos`, `keywords`, `photo_keywords`)에 저장하고 `/ai/edges`로 연결 관계 갱신
- **Content-Type**: `multipart/form-data`
- **요청 파라미터**: `keywords` (선택), `recompute_edges` (기본 `true`), `file` (선택: 미전달 시 Blob에서 조회)
- **응답 (`200 OK`)**: `RemoteAIAnalyzeResponse` (`safety`, `embedding_dim`, `saved_keywords`, `suggestions`, `edges_updated`)

### `POST /api/ai/photos/{photoId}/keywords/apply`
- **설명**: 외부 AI API `POST /ai/keywords/apply` 호출로 키워드 추가(`add`), 추천 수락(`accept`), 삭제(`remove`) 반영 후 DB 동기화 및 엣지 재계산
- **요청 본문**: `{"add": ["초코"], "accept": ["sea"], "remove": ["gradient"], "recompute_edges": true}`

### `POST /api/ai/photos/{photoId}/edges`
- **설명**: DB의 분석된 사진 데이터를 외부 AI API `POST /ai/edges`에 전송해 대상 사진의 연결 관계(최대 6개) 계산 및 `edges` 테이블 저장

### `POST /api/ai/graph/recompute`
- **설명**: DB 사진 데이터를 외부 AI API `POST /ai/graph`에 전송해 전체 그래프 연결 재계산 및 저장

### `POST /api/ai/recommend`
- **설명**: 외부 AI API `POST /ai/recommend`를 호출해 특정 키워드/주제 기준 전시장 추천 사진 목록 반환
- **요청 본문**: `{"label": "sea", "top_n": 6, "nickname": "민수"}`

### `POST /api/ai/analysis`
- **설명**: 이미 계산된 사진 임베딩 벡터 및 추출 키워드 JSON을 직접 전달받아 저장하고, 코사인 유사도 기반 `edges`를 계산/갱신 (수동 결과 수신용)
- **요청 본문**:
```json
{
  "photo_id": 1,
  "embedding": [0.12, -0.34, 0.56],
  "keywords": [
    {
      "name_ko": "바다",
      "category": "자연",
      "prompts_en": "blue ocean waves on sunny day",
      "score": 0.94,
      "vector": [0.11, -0.30, 0.52]
    }
  ],
  "replace_ai_keywords": true,
  "recompute_edges": true,
  "similarity_threshold": 0.5,
  "top_k": 10
}
```
- **응답 (`200 OK`)**:
```json
{
  "message": "AI 분석 결과 저장 완료",
  "photo_id": 1,
  "embedding_saved": true,
  "saved_keywords": [...],
  "edges_updated": 2
}
```

### `POST /api/ai/edges`
- **설명**: AI 모듈이 직접 계산한 사진 간 유사도 엣지 일괄 저장
- **요청 본문**:
```json
{
  "edges": [
    {"src_id": 1, "dst_id": 2, "weight": 0.87}
  ],
  "bidirectional": true
}
```

### `GET /api/ai/keywords`
- **설명**: DB에 등록된 전체 키워드 목록 조회 (`?category=...` 필터 지원)

---

## 4. Graph API

### `GET /api/graph`
- **설명**: 그래프 시각화를 위한 전체 사진 노드, 키워드 노드, 사진 간 유사도 엣지, 사진-키워드 연결 조회
- **쿼리 파라미터**: `keyword` (선택), `min_weight` (기본 `0.0`), `include_keywords` (기본 `true`)
- **응답 (`200 OK`)**:
```json
{
  "nodes": [
    {
      "id": 1,
      "blob_path": "originals/sample.jpg",
      "thumb_path": "thumbnails/sample_thumb.jpg",
      "blob_url": "https://...",
      "thumb_url": "https://...",
      "nickname": "민수",
      "created_at": "2026-12-02T01:20:00",
      "keywords": [...]
    }
  ],
  "edges": [
    {"src_id": 1, "dst_id": 2, "weight": 0.87}
  ],
  "keyword_nodes": [
    {"id": 3, "name_ko": "바다", "category": "자연", "photo_count": 4}
  ],
  "photo_keyword_edges": [
    {"photo_id": 1, "keyword_id": 3, "score": 0.94, "source": "ai"}
  ]
}
```

### `GET /api/photos/{photoId}/related`
- **설명**: 특정 사진과 유사도 엣지로 연결된 사진 목록 조회 (`limit` 기본 `10`, 최대 `50`)

### `GET /api/graph/keywords/{keywordId}`
- **설명**: 특정 키워드와 연관된 사진 및 서브그래프 조회

### `POST /api/graph/edges`
- **설명**: 사진 간 연결 가중치 저장/갱신

---

## 5. Exhibitions API (`/api/exhibitions`)

> **제약 조건**: 전시장에는 **최대 6장**의 사진만 등록할 수 있으며, 중복된 `photo_id`는 허용되지 않습니다.

### `POST /api/exhibitions`
- **요청 본문**:
```json
{
  "nickname": "민수",
  "keyword": "바다",
  "title": "여름 바다 기억",
  "description": "파도가 치던 여름의 사진 모음",
  "photo_ids": [1, 2, 3]
}
```
- **응답 (`201 Created`)**: `ExhibitionDetail`
- **오류**: `400`/`422` (사진 6장 초과 또는 중복 ID), `404` (존재하지 않는 `photo_id`)

### `GET /api/exhibitions`
- **설명**: 전시장 목록 조회 (`skip`, `limit`, `keyword`, `nickname` 지원)

### `GET /api/exhibitions/{exhibitionId}`
- **설명**: 전시장 상세 및 포함된 사진 목록(`sort_order` 순) 조회

### `PATCH /api/exhibitions/{exhibitionId}`
- **설명**: 전시장 제목/설명/주제/사진 목록(최대 6장) 수정

### `DELETE /api/exhibitions/{exhibitionId}`
- **설명**: 전시장 삭제

---

## 6. Guestbook API (`/api/exhibitions/{exhibitionId}/guestbook`)

### `POST /api/exhibitions/{exhibitionId}/guestbook`
- **요청 본문**:
```json
{
  "nickname": "지영",
  "text": "사진 색감이 너무 따뜻하네요!"
}
```
- **응답 (`201 Created`)**: `GuestbookOut`

### `GET /api/exhibitions/{exhibitionId}/guestbook`
- **설명**: 전시장별 방명록 최신순 목록 조회 (`skip`, `limit`)
