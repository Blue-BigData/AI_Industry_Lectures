# Memory Graph Backend

Memory Graph 프로젝트의 FastAPI 기반 백엔드 서비스입니다.

## 폴더 구조

```text
backend/
├── main.py                  # FastAPI 앱 진입점, CORS 및 예외 핸들러
├── config.py                # 환경변수(.env) 및 공통 설정 관리
├── database.py              # Azure SQL Database 연결, 트랜잭션, 스키마 초기화
├── schema.sql               # 8개 테이블 및 인덱스 DDL
├── requirements.txt         # Python 의존성 목록
├── .env.example             # 환경변수 예시 템플릿
├── .gitignore               # Git 제외 대상 (.env, .venv 등)
├── API_SPEC.md              # 전체 API 상세 명세서
├── routers/                 # HTTP 엔드포인트 라우터
│   ├── health.py
│   ├── photos.py
│   ├── ai.py
│   ├── graph.py
│   ├── exhibitions.py
│   └── guestbook.py
├── services/                # 비즈니스 로직 및 DB/Storage 처리
│   ├── storage_service.py
│   ├── photo_service.py
│   ├── ai_service.py
│   ├── graph_service.py
│   ├── exhibition_service.py
│   └── guestbook_service.py
├── models/                  # 도메인/테이블 상수 및 엔티티 모델
│   └── db_models.py
├── schemas/                 # Pydantic 요청/응답 검증 스키마
│   ├── common.py
│   ├── photo.py
│   ├── ai.py
│   ├── graph.py
│   ├── exhibition.py
│   └── guestbook.py
└── tests/                   # 백엔드 API 및 로직 단위 테스트
    └── test_api.py
```

## 사전 준비 및 환경변수 설정

1. Python 3.12 가상환경 활성화 및 패키지 설치:
   ```bash
   cd backend
   python -m venv .venv
   # Windows PowerShell
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

2. Azure SQL Database 연결을 위한 ODBC Driver 확인:
   - `SQL_CONNECTION_STRING`에 `Driver={ODBC Driver 18 for SQL Server}`를 사용하는 경우, 실행 환경에 **Microsoft ODBC Driver 18 for SQL Server**가 설치되어 있어야 합니다.

3. `.env` 파일 설정 (`.env.example` 참고):
   ```env
   SQL_CONNECTION_STRING=Driver={ODBC Driver 18 for SQL Server};Server=tcp:<server>.database.windows.net,1433;Database=<db>;Uid=<user>;Pwd={<password>};Encrypt=yes;TrustServerCertificate=no;Connection Timeout=30;
   AZURE_STORAGE_CONNECTION_STRING=DefaultEndpointsProtocol=https;AccountName=<account>;AccountKey=<key>;EndpointSuffix=core.windows.net
   AZURE_STORAGE_CONTAINER_NAME=memorygraph-photos
   AI_SERVICE_URL=https://<your-ai-service>.azurewebsites.net
   AI_SERVICE_KEY=<your-ai-api-key>
   ```

## 서버 실행 및 DB 초기화

```bash
cd backend
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

1. Swagger UI 접속: `http://localhost:8000/docs`
2. 헬스 체크: `GET /health`
3. 테이블 생성/업데이트: `POST /init-db`

## 테스트 실행

```bash
cd backend
pytest -v
```
