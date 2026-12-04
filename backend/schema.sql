-- Memory Graph Database Schema (Azure SQL Database)
-- 8개 핵심 테이블 및 프론트엔드/인증 호환 마이그레이션

-- 1. users: 사용자 정보, 이메일/비밀번호 및 닉네임
IF OBJECT_ID(N'dbo.users', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.users (
        id            INT IDENTITY(1,1) PRIMARY KEY,
        email         NVARCHAR(255)   NULL,
        password_hash NVARCHAR(255)   NULL,
        nickname      NVARCHAR(50)    NOT NULL,
        created_at    DATETIME2       NOT NULL DEFAULT SYSUTCDATETIME(),
        CONSTRAINT UQ_users_nickname UNIQUE (nickname)
    );
END;
GO

IF COL_LENGTH(N'dbo.users', N'email') IS NULL
    ALTER TABLE dbo.users ADD email NVARCHAR(255) NULL;
IF COL_LENGTH(N'dbo.users', N'password_hash') IS NULL
    ALTER TABLE dbo.users ADD password_hash NVARCHAR(255) NULL;
GO

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'UQ_users_email' AND object_id = OBJECT_ID(N'dbo.users'))
    CREATE UNIQUE INDEX UQ_users_email ON dbo.users(email) WHERE email IS NOT NULL;
GO

-- 2. photos: 사진 기본 정보, Blob Storage 경로 및 이미지 임베딩
IF OBJECT_ID(N'dbo.photos', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.photos (
        id          INT IDENTITY(1,1) PRIMARY KEY,
        user_id     INT             NULL,
        nickname    NVARCHAR(50)    NULL,
        blob_path   NVARCHAR(400)   NOT NULL,
        thumb_path  NVARCHAR(400)   NULL,
        blob_url    NVARCHAR(1000)  NULL,
        thumb_url   NVARCHAR(1000)  NULL,
        embedding   VARBINARY(MAX)  NULL,
        is_analyzed BIT             NOT NULL DEFAULT 0,
        created_at  DATETIME2       NOT NULL DEFAULT SYSUTCDATETIME(),
        CONSTRAINT FK_photos_user FOREIGN KEY (user_id) REFERENCES dbo.users(id) ON DELETE SET NULL
    );
END;
GO

IF COL_LENGTH(N'dbo.photos', N'user_id') IS NULL
    ALTER TABLE dbo.photos ADD user_id INT NULL CONSTRAINT FK_photos_user_mig FOREIGN KEY REFERENCES dbo.users(id) ON DELETE SET NULL;
IF COL_LENGTH(N'dbo.photos', N'nickname') IS NULL
    ALTER TABLE dbo.photos ADD nickname NVARCHAR(50) NULL;
IF COL_LENGTH(N'dbo.photos', N'blob_url') IS NULL
    ALTER TABLE dbo.photos ADD blob_url NVARCHAR(1000) NULL;
IF COL_LENGTH(N'dbo.photos', N'thumb_url') IS NULL
    ALTER TABLE dbo.photos ADD thumb_url NVARCHAR(1000) NULL;
IF COL_LENGTH(N'dbo.photos', N'is_analyzed') IS NULL
    ALTER TABLE dbo.photos ADD is_analyzed BIT NOT NULL CONSTRAINT DF_photos_is_analyzed DEFAULT 0;
GO

-- 3. keywords: AI 및 사용자 키워드 정보 저장
IF OBJECT_ID(N'dbo.keywords', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.keywords (
        id          INT IDENTITY(1,1) PRIMARY KEY,
        category    NVARCHAR(50)    NOT NULL DEFAULT 'general',
        name_ko     NVARCHAR(50)    NOT NULL,
        prompts_en  NVARCHAR(MAX)   NULL,
        vector      VARBINARY(MAX)  NULL,
        CONSTRAINT UQ_keywords_name_ko UNIQUE (name_ko)
    );
END;
GO

-- 4. photo_keywords: 사진-키워드 연결 관계 및 관련도 점수
IF OBJECT_ID(N'dbo.photo_keywords', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.photo_keywords (
        photo_id    INT             NOT NULL,
        keyword_id  INT             NOT NULL,
        score       FLOAT           NOT NULL DEFAULT 0.0,
        source      NVARCHAR(10)    NOT NULL DEFAULT 'ai',
        created_at  DATETIME2       NOT NULL DEFAULT SYSUTCDATETIME(),
        PRIMARY KEY (photo_id, keyword_id),
        CONSTRAINT FK_photo_keywords_photo   FOREIGN KEY (photo_id)   REFERENCES dbo.photos(id)   ON DELETE CASCADE,
        CONSTRAINT FK_photo_keywords_keyword FOREIGN KEY (keyword_id) REFERENCES dbo.keywords(id) ON DELETE CASCADE,
        CONSTRAINT CK_photo_keywords_source  CHECK (source IN ('ai', 'user'))
    );
END;
GO

IF COL_LENGTH(N'dbo.photo_keywords', N'created_at') IS NULL
    ALTER TABLE dbo.photo_keywords ADD created_at DATETIME2 NOT NULL CONSTRAINT DF_pk_created_at DEFAULT SYSUTCDATETIME();
GO

-- 5. edges: 사진 간 유사도 기반 연결 관계
IF OBJECT_ID(N'dbo.edges', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.edges (
        src_id      INT             NOT NULL,
        dst_id      INT             NOT NULL,
        weight      FLOAT           NOT NULL DEFAULT 0.0,
        PRIMARY KEY (src_id, dst_id),
        CONSTRAINT FK_edges_src FOREIGN KEY (src_id) REFERENCES dbo.photos(id) ON DELETE NO ACTION,
        CONSTRAINT FK_edges_dst FOREIGN KEY (dst_id) REFERENCES dbo.photos(id) ON DELETE NO ACTION,
        CONSTRAINT CK_edges_no_self_loop CHECK (src_id <> dst_id)
    );
END;
GO

-- 6. exhibitions: 전시장 정보
IF OBJECT_ID(N'dbo.exhibitions', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.exhibitions (
        id            INT IDENTITY(1,1) PRIMARY KEY,
        user_id       INT             NULL,
        nickname      NVARCHAR(50)    NOT NULL,
        keyword       NVARCHAR(50)    NULL,
        keywords_json NVARCHAR(MAX)   NULL,
        title         NVARCHAR(100)   NOT NULL,
        description   NVARCHAR(1000)  NULL,
        created_at    DATETIME2       NOT NULL DEFAULT SYSUTCDATETIME(),
        CONSTRAINT FK_exhibitions_user FOREIGN KEY (user_id) REFERENCES dbo.users(id) ON DELETE SET NULL
    );
END;
GO

IF COL_LENGTH(N'dbo.exhibitions', N'user_id') IS NULL
    ALTER TABLE dbo.exhibitions ADD user_id INT NULL CONSTRAINT FK_exhibitions_user_mig FOREIGN KEY REFERENCES dbo.users(id) ON DELETE SET NULL;
IF COL_LENGTH(N'dbo.exhibitions', N'keywords_json') IS NULL
    ALTER TABLE dbo.exhibitions ADD keywords_json NVARCHAR(MAX) NULL;
GO

-- 7. exhibition_photos: 전시장-사진 연결, 표시 순서 및 작품 설명
IF OBJECT_ID(N'dbo.exhibition_photos', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.exhibition_photos (
        exhibition_id INT           NOT NULL,
        photo_id      INT           NOT NULL,
        sort_order    INT           NOT NULL DEFAULT 0,
        description   NVARCHAR(500) NULL,
        PRIMARY KEY (exhibition_id, photo_id),
        CONSTRAINT FK_exhibition_photos_exhibition FOREIGN KEY (exhibition_id) REFERENCES dbo.exhibitions(id) ON DELETE CASCADE,
        CONSTRAINT FK_exhibition_photos_photo      FOREIGN KEY (photo_id)      REFERENCES dbo.photos(id)      ON DELETE CASCADE
    );
END;
GO

IF COL_LENGTH(N'dbo.exhibition_photos', N'description') IS NULL
    ALTER TABLE dbo.exhibition_photos ADD description NVARCHAR(500) NULL;
GO

-- 8. guestbook: 전시장 방명록
IF OBJECT_ID(N'dbo.guestbook', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.guestbook (
        id              INT IDENTITY(1,1) PRIMARY KEY,
        exhibition_id   INT             NOT NULL,
        user_id         INT             NULL,
        nickname        NVARCHAR(50)    NOT NULL,
        text            NVARCHAR(500)   NOT NULL,
        color           INT             NOT NULL DEFAULT 0,
        created_at      DATETIME2       NOT NULL DEFAULT SYSUTCDATETIME(),
        CONSTRAINT FK_guestbook_exhibition FOREIGN KEY (exhibition_id) REFERENCES dbo.exhibitions(id) ON DELETE CASCADE,
        CONSTRAINT FK_guestbook_user       FOREIGN KEY (user_id)       REFERENCES dbo.users(id)       ON DELETE SET NULL
    );
END;
GO

IF COL_LENGTH(N'dbo.guestbook', N'user_id') IS NULL
    ALTER TABLE dbo.guestbook ADD user_id INT NULL CONSTRAINT FK_guestbook_user_mig FOREIGN KEY REFERENCES dbo.users(id) ON DELETE SET NULL;
IF COL_LENGTH(N'dbo.guestbook', N'color') IS NULL
    ALTER TABLE dbo.guestbook ADD color INT NOT NULL CONSTRAINT DF_guestbook_color DEFAULT 0;
GO

-- 조회 성능용 인덱스
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_photo_keywords_keyword_id' AND object_id = OBJECT_ID(N'dbo.photo_keywords'))
    CREATE INDEX IX_photo_keywords_keyword_id ON dbo.photo_keywords(keyword_id);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_edges_dst_id' AND object_id = OBJECT_ID(N'dbo.edges'))
    CREATE INDEX IX_edges_dst_id ON dbo.edges(dst_id);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_exhibition_photos_photo_id' AND object_id = OBJECT_ID(N'dbo.exhibition_photos'))
    CREATE INDEX IX_exhibition_photos_photo_id ON dbo.exhibition_photos(photo_id);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_guestbook_exhibition_id' AND object_id = OBJECT_ID(N'dbo.guestbook'))
    CREATE INDEX IX_guestbook_exhibition_id ON dbo.guestbook(exhibition_id, created_at DESC);
GO
