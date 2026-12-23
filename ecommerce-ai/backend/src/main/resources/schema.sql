-- 工业品垂直 AI 销售服务平台建表脚本（SQL Server，幂等：表已存在则跳过）
-- 由 spring.sql.init 每次启动自动执行；不使用 GO / BEGIN...END，保持单语句可被脚本解析器分割

IF OBJECT_ID('sys_user', 'U') IS NULL
CREATE TABLE sys_user (
    id          BIGINT IDENTITY(1,1) PRIMARY KEY,
    username    NVARCHAR(64)  NOT NULL,
    nickname    NVARCHAR(64)  NULL,
    password    NVARCHAR(128) NOT NULL,
    role        NVARCHAR(32)  NOT NULL DEFAULT 'USER',
    department  NVARCHAR(64)  NULL,
    status      INT           NOT NULL DEFAULT 1,
    deleted     INT           NOT NULL DEFAULT 0,
    create_time DATETIME2     NULL,
    update_time DATETIME2     NULL,
    CONSTRAINT uk_sys_user_username UNIQUE (username)
);

IF OBJECT_ID('chat_conversation', 'U') IS NULL
CREATE TABLE chat_conversation (
    id          BIGINT IDENTITY(1,1) PRIMARY KEY,
    user_id     BIGINT        NOT NULL,
    title       NVARCHAR(255) NULL,
    mode        NVARCHAR(16)  NOT NULL DEFAULT 'fast',
    multi       INT           NOT NULL DEFAULT 0,
    deleted     INT           NOT NULL DEFAULT 0,
    create_time DATETIME2     NULL,
    update_time DATETIME2     NULL
);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_conv_user')
CREATE INDEX idx_conv_user ON chat_conversation (user_id);

IF OBJECT_ID('chat_message', 'U') IS NULL
CREATE TABLE chat_message (
    id              BIGINT IDENTITY(1,1) PRIMARY KEY,
    conversation_id BIGINT        NOT NULL,
    user_id         BIGINT        NOT NULL,
    role            NVARCHAR(16)  NOT NULL,
    content         NVARCHAR(MAX) NULL,
    trace           NVARCHAR(MAX) NULL,
    mode            NVARCHAR(16)  NULL,
    multi           INT           NULL,
    create_time     DATETIME2     NULL,
    update_time     DATETIME2     NULL
);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_msg_conv')
CREATE INDEX idx_msg_conv ON chat_message (conversation_id);

IF OBJECT_ID('kb_file', 'U') IS NULL
CREATE TABLE kb_file (
    id          BIGINT IDENTITY(1,1) PRIMARY KEY,
    user_id     BIGINT        NOT NULL,
    file_name   NVARCHAR(255) NOT NULL,
    file_type   NVARCHAR(32)  NULL,
    file_size   BIGINT        NULL,
    file_path   NVARCHAR(512) NULL,
    status      NVARCHAR(16)  NOT NULL DEFAULT 'PENDING',
    remark      NVARCHAR(512) NULL,
    deleted     INT           NOT NULL DEFAULT 0,
    create_time DATETIME2     NULL,
    update_time DATETIME2     NULL
);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_kb_file_user')
CREATE INDEX idx_kb_file_user ON kb_file (user_id);

IF OBJECT_ID('sys_audit_log', 'U') IS NULL
CREATE TABLE sys_audit_log (
    id          BIGINT IDENTITY(1,1) PRIMARY KEY,
    user_id     BIGINT        NULL,
    username    NVARCHAR(64)  NULL,
    module      NVARCHAR(64)  NULL,
    action      NVARCHAR(64)  NULL,
    detail      NVARCHAR(1024) NULL,
    ip          NVARCHAR(64)  NULL,
    create_time DATETIME2     NULL,
    update_time DATETIME2     NULL
);

IF OBJECT_ID('agent_run', 'U') IS NULL
CREATE TABLE agent_run (
    id          BIGINT IDENTITY(1,1) PRIMARY KEY,
    run_id      NVARCHAR(64)  NOT NULL,
    user_id     BIGINT        NULL,
    task        NVARCHAR(MAX) NULL,
    mode        NVARCHAR(16)  NULL,
    status      NVARCHAR(16)  NOT NULL DEFAULT 'SUCCESS',
    answer      NVARCHAR(MAX) NULL,
    score       FLOAT         NULL,
    duration_ms BIGINT        NULL,
    deleted     INT           NOT NULL DEFAULT 0,
    create_time DATETIME2     NULL,
    update_time DATETIME2     NULL
);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_agent_run_id')
CREATE INDEX idx_agent_run_id ON agent_run (run_id);

IF OBJECT_ID('agent_event', 'U') IS NULL
CREATE TABLE agent_event (
    id          BIGINT IDENTITY(1,1) PRIMARY KEY,
    run_id      NVARCHAR(64)  NOT NULL,
    seq         INT           NOT NULL,
    event_type  NVARCHAR(32)  NULL,
    node        NVARCHAR(32)  NULL,
    payload     NVARCHAR(MAX) NULL,
    create_time DATETIME2     NULL
);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_agent_event_run')
CREATE INDEX idx_agent_event_run ON agent_event (run_id);

IF OBJECT_ID('eval_case', 'U') IS NULL
CREATE TABLE eval_case (
    id          BIGINT IDENTITY(1,1) PRIMARY KEY,
    group_name  NVARCHAR(64)  NULL,
    question    NVARCHAR(MAX) NOT NULL,
    expected    NVARCHAR(MAX) NULL,
    expect_docs NVARCHAR(512) NULL,
    source      NVARCHAR(32)  NULL,
    enabled     INT           NOT NULL DEFAULT 1,
    deleted     INT           NOT NULL DEFAULT 0,
    create_time DATETIME2     NULL,
    update_time DATETIME2     NULL
);

IF OBJECT_ID('eval_run', 'U') IS NULL
CREATE TABLE eval_run (
    id          BIGINT IDENTITY(1,1) PRIMARY KEY,
    plan_id     BIGINT        NULL,
    mode        NVARCHAR(16)  NULL,
    status      NVARCHAR(16)  NOT NULL DEFAULT 'RUNNING',
    total       INT           NULL,
    passed      INT           NULL,
    avg_score   FLOAT         NULL,
    deleted     INT           NOT NULL DEFAULT 0,
    create_time DATETIME2     NULL,
    update_time DATETIME2     NULL
);

IF OBJECT_ID('eval_result', 'U') IS NULL
CREATE TABLE eval_result (
    id           BIGINT IDENTITY(1,1) PRIMARY KEY,
    run_id       BIGINT        NOT NULL,
    case_id      BIGINT        NULL,
    question     NVARCHAR(MAX) NULL,
    answer       NVARCHAR(MAX) NULL,
    score        FLOAT         NULL,
    passed       INT           NULL,
    manual_score FLOAT         NULL,
    create_time  DATETIME2     NULL,
    update_time  DATETIME2     NULL
);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_eval_result_run')
CREATE INDEX idx_eval_result_run ON eval_result (run_id);

IF OBJECT_ID('eval_plan', 'U') IS NULL
CREATE TABLE eval_plan (
    id          BIGINT IDENTITY(1,1) PRIMARY KEY,
    name        NVARCHAR(128) NOT NULL,
    mode        NVARCHAR(16)  NULL,
    top_k       INT           NULL,
    enabled     INT           NOT NULL DEFAULT 1,
    deleted     INT           NOT NULL DEFAULT 0,
    create_time DATETIME2     NULL,
    update_time DATETIME2     NULL
);

IF OBJECT_ID('product_sync_log', 'U') IS NULL
CREATE TABLE product_sync_log (
    id          BIGINT IDENTITY(1,1) PRIMARY KEY,
    model       NVARCHAR(64)  NOT NULL,
    action      NVARCHAR(32)  NULL,
    detail      NVARCHAR(1024) NULL,
    source      NVARCHAR(32)  NULL,
    deleted     INT           NOT NULL DEFAULT 0,
    create_time DATETIME2     NULL,
    update_time DATETIME2     NULL
);

IF OBJECT_ID('token_quota', 'U') IS NULL
CREATE TABLE token_quota (
    id          BIGINT IDENTITY(1,1) PRIMARY KEY,
    user_id     BIGINT        NOT NULL,
    quota       BIGINT        NOT NULL DEFAULT 500000,
    used        BIGINT        NOT NULL DEFAULT 0,
    create_time DATETIME2     NULL,
    update_time DATETIME2     NULL
);

IF OBJECT_ID('token_usage', 'U') IS NULL
CREATE TABLE token_usage (
    id            BIGINT IDENTITY(1,1) PRIMARY KEY,
    user_id       BIGINT        NOT NULL,
    scene         NVARCHAR(64)  NULL,
    mode          NVARCHAR(16)  NULL,
    model         NVARCHAR(64)  NULL,
    input_tokens  BIGINT        NULL,
    output_tokens BIGINT        NULL,
    latency_ms    BIGINT        NULL,
    cache_hit     INT           NULL,
    create_time   DATETIME2     NULL,
    update_time   DATETIME2     NULL
);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_token_usage_user')
CREATE INDEX idx_token_usage_user ON token_usage (user_id);

IF OBJECT_ID('runtime_config', 'U') IS NULL
CREATE TABLE runtime_config (
    id           BIGINT IDENTITY(1,1) PRIMARY KEY,
    config_key   NVARCHAR(128) NOT NULL,
    config_value NVARCHAR(MAX) NULL,
    description  NVARCHAR(512) NULL,
    create_time  DATETIME2     NULL,
    update_time  DATETIME2     NULL
);

IF OBJECT_ID('material_asset', 'U') IS NULL
CREATE TABLE material_asset (
    id          BIGINT IDENTITY(1,1) PRIMARY KEY,
    title       NVARCHAR(255) NOT NULL,
    category    NVARCHAR(64)  NULL,
    content     NVARCHAR(MAX) NULL,
    source_file NVARCHAR(255) NULL,
    status      NVARCHAR(16)  NOT NULL DEFAULT 'DRAFT',
    deleted     INT           NOT NULL DEFAULT 0,
    create_time DATETIME2     NULL,
    update_time DATETIME2     NULL
);
