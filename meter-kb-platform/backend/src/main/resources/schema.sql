-- 电表知识库平台建表脚本（SQL Server，幂等：表已存在则跳过）
-- 由 spring.sql.init 每次启动自动执行

IF OBJECT_ID('sys_user', 'U') IS NULL
CREATE TABLE sys_user (
    id          BIGINT IDENTITY(1,1) PRIMARY KEY,
    username    NVARCHAR(50)  NOT NULL,
    password    NVARCHAR(100) NOT NULL,
    nickname    NVARCHAR(50)  NULL,
    role        NVARCHAR(20)  NOT NULL DEFAULT 'USER',      -- USER / ADMIN
    status      INT           NOT NULL DEFAULT 1,           -- 1 启用 / 0 禁用
    deleted     INT           NOT NULL DEFAULT 0,
    create_time DATETIME2     NULL,
    update_time DATETIME2     NULL,
    CONSTRAINT uk_sys_user_username UNIQUE (username)
);

-- P1 技能治理：用户部门用于 SKILL.md 的 permissions.departments 授权
IF COL_LENGTH('sys_user', 'department') IS NULL
ALTER TABLE sys_user ADD department NVARCHAR(50) NULL;

IF OBJECT_ID('chat_conversation', 'U') IS NULL
CREATE TABLE chat_conversation (
    id          BIGINT IDENTITY(1,1) PRIMARY KEY,
    user_id     BIGINT       NOT NULL,
    thread_id   NVARCHAR(64) NOT NULL,                      -- AI 侧记忆隔离 id（uuid）
    title       NVARCHAR(200) NULL,
    mode        NVARCHAR(10) NOT NULL DEFAULT 'fast',       -- fast / deep
    deleted     INT          NOT NULL DEFAULT 0,
    create_time DATETIME2    NULL,
    update_time DATETIME2    NULL
);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_conv_user')
CREATE INDEX idx_conv_user ON chat_conversation (user_id);

IF OBJECT_ID('chat_message', 'U') IS NULL
CREATE TABLE chat_message (
    id              BIGINT IDENTITY(1,1) PRIMARY KEY,
    conversation_id BIGINT        NOT NULL,
    role            NVARCHAR(20)  NOT NULL,                 -- user / assistant
    content         NVARCHAR(MAX) NULL,
    trace           NVARCHAR(MAX) NULL,                      -- Agent 工具调用轨迹 JSON
    deleted         INT           NOT NULL DEFAULT 0,
    create_time     DATETIME2     NULL,
    update_time     DATETIME2     NULL
);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_msg_conv')
CREATE INDEX idx_msg_conv ON chat_message (conversation_id);

IF OBJECT_ID('kb_file', 'U') IS NULL
CREATE TABLE kb_file (
    id           BIGINT IDENTITY(1,1) PRIMARY KEY,
    file_name    NVARCHAR(255) NOT NULL,                    -- 原始文件名（入库去重键）
    stored_name  NVARCHAR(255) NOT NULL,                    -- 上传目录中的 uuid 文件名
    file_path    NVARCHAR(500) NOT NULL,
    file_size    BIGINT        NOT NULL DEFAULT 0,
    uploader_id  BIGINT        NOT NULL,
    status       NVARCHAR(20)  NOT NULL DEFAULT 'PENDING',  -- PENDING/APPROVED/REJECTED/INGESTED
    auditor_id   BIGINT        NULL,
    audit_remark NVARCHAR(500) NULL,
    audit_time   DATETIME2     NULL,
    ingested     INT           NOT NULL DEFAULT 0,          -- 是否已写入向量库
    deleted      INT           NOT NULL DEFAULT 0,
    create_time  DATETIME2     NULL,
    update_time  DATETIME2     NULL
);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_file_uploader')
CREATE INDEX idx_file_uploader ON kb_file (uploader_id);

IF OBJECT_ID('sys_audit_log', 'U') IS NULL
CREATE TABLE sys_audit_log (
    id          BIGINT IDENTITY(1,1) PRIMARY KEY,
    user_id     BIGINT        NULL,
    username    NVARCHAR(50)  NULL,
    operation   NVARCHAR(100) NULL,
    method      NVARCHAR(200) NULL,
    params      NVARCHAR(MAX) NULL,
    ip          NVARCHAR(50)  NULL,
    create_time DATETIME2     NULL
);

-- ---- 评测 & 质控：用例集 / 评测批次 / 逐条结果 ----

IF OBJECT_ID('eval_case', 'U') IS NULL
CREATE TABLE eval_case (
    id             BIGINT        IDENTITY(1,1) PRIMARY KEY,
    group_name     NVARCHAR(50)  NOT NULL DEFAULT N'通用',   -- 故障类/协议类/校准规范类...
    question       NVARCHAR(1000) NOT NULL,
    expected_answer NVARCHAR(MAX) NULL,                      -- 预期标准答案（算 BLEU/ROUGE）
    expected_docs  NVARCHAR(1000) NULL,                      -- 期望召回文档，逗号分隔（算 Recall@k/MRR）
    enabled        INT           NOT NULL DEFAULT 1,         -- 1 参与评测 / 0 停用
    deleted        INT           NOT NULL DEFAULT 0,
    create_time    DATETIME2     NULL,
    update_time    DATETIME2     NULL
);

IF OBJECT_ID('eval_run', 'U') IS NULL
CREATE TABLE eval_run (
    id             BIGINT        IDENTITY(1,1) PRIMARY KEY,
    name           NVARCHAR(200) NULL,
    status         NVARCHAR(20)  NOT NULL DEFAULT 'RUNNING',   -- RUNNING/DONE/FAILED
    mode           NVARCHAR(10)  NOT NULL DEFAULT 'deep',
    k              INT           NOT NULL DEFAULT 5,
    case_count     INT           NOT NULL DEFAULT 0,
    pass_count     INT           NOT NULL DEFAULT 0,
    pass_rate      FLOAT         NOT NULL DEFAULT 0,
    avg_recall     FLOAT         NULL,
    avg_precision  FLOAT         NULL,
    avg_mrr        FLOAT         NULL,
    avg_bleu       FLOAT         NULL,
    avg_rouge      FLOAT         NULL,
    avg_citation   FLOAT         NULL,
    avg_hallucination FLOAT      NULL,
    metrics_json   NVARCHAR(MAX) NULL,                       -- 完整聚合（含分组统计）
    error_msg      NVARCHAR(1000) NULL,
    created_by     BIGINT        NULL,
    deleted        INT           NOT NULL DEFAULT 0,
    create_time    DATETIME2     NULL,
    update_time    DATETIME2     NULL
);

IF OBJECT_ID('eval_result', 'U') IS NULL
CREATE TABLE eval_result (
    id                BIGINT        IDENTITY(1,1) PRIMARY KEY,
    run_id            BIGINT        NOT NULL,
    case_id           BIGINT        NULL,
    group_name        NVARCHAR(50)  NULL,
    question          NVARCHAR(1000) NULL,
    expected_answer   NVARCHAR(MAX) NULL,
    expected_docs     NVARCHAR(1000) NULL,
    ranked_docs       NVARCHAR(1000) NULL,
    answer            NVARCHAR(MAX) NULL,
    recall_at_k       FLOAT         NULL,
    precision_at_k    FLOAT         NULL,
    mrr               FLOAT         NULL,
    hit_at_k          FLOAT         NULL,
    citation_accuracy FLOAT         NULL,
    hallucination_rate FLOAT        NULL,
    unsupported       NVARCHAR(MAX) NULL,                        -- 未被检索上下文支撑的句子（疑似幻觉）
    bleu              FLOAT         NULL,
    rouge_l           FLOAT         NULL,
    passed            INT           NOT NULL DEFAULT 0,
    fail_reason       NVARCHAR(1000) NULL,
    error_msg         NVARCHAR(1000) NULL,
    latency_ms        BIGINT        NULL,
    -- 人工评测：评分 1-5 + 错误类型标注 + 备注
    manual_score      INT           NULL,
    manual_error_type NVARCHAR(50)  NULL,
    manual_comment    NVARCHAR(1000) NULL,
    deleted           INT           NOT NULL DEFAULT 0,         -- 与 BaseEntity 对齐，逻辑删除
    create_time       DATETIME2     NULL,
    update_time       DATETIME2     NULL
);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_eval_result_run')
CREATE INDEX idx_eval_result_run ON eval_result (run_id);

-- ==================== 评测增强：来源 / 方案 / 对话评测轨迹 ====================
-- 用例来源：manual 人工创建 / chat 由对话评测轨迹沉淀
IF COL_LENGTH('eval_case','source') IS NULL
ALTER TABLE eval_case ADD source VARCHAR(20) NOT NULL DEFAULT 'manual';

-- 批次可关联某个评测方案（临时发起时为空）
IF COL_LENGTH('eval_run','plan_id') IS NULL
ALTER TABLE eval_run ADD plan_id BIGINT NULL;
IF COL_LENGTH('eval_run','plan_name') IS NULL
ALTER TABLE eval_run ADD plan_name VARCHAR(128) NULL;

-- 评测方案：把模式 / 召回位 / 通过阈值 / 指标权重 / 用例范围沉淀为可复用方案
IF OBJECT_ID('eval_plan', 'U') IS NULL
CREATE TABLE eval_plan (
    id             BIGINT        IDENTITY(1,1) PRIMARY KEY,
    name           NVARCHAR(128) NOT NULL,
    mode           VARCHAR(20)   NOT NULL DEFAULT 'deep',   -- fast/deep/auto
    k              INT           NOT NULL DEFAULT 5,
    group_name     NVARCHAR(64)  NULL,                       -- 限定分组，空为全部分组
    pass_threshold FLOAT         NULL,                       -- 通过率阈值（0-1）
    weights_json   NVARCHAR(1000) NULL,                      -- 指标权重（JSON）
    case_ids_json  NVARCHAR(2000) NULL,                      -- 方案绑定的用例 id 列表（JSON）
    created_by     BIGINT        NULL,
    deleted        INT           NOT NULL DEFAULT 0,
    create_time    DATETIME2     NULL,
    update_time    DATETIME2     NULL
);

-- 对话评测轨迹：开启评测模式后自动记录每次问答，可一键沉淀为回归用例
IF OBJECT_ID('chat_eval_trace', 'U') IS NULL
CREATE TABLE chat_eval_trace (
    id              BIGINT        IDENTITY(1,1) PRIMARY KEY,
    conversation_id VARCHAR(64)   NULL,
    message_id      BIGINT        NULL,
    question        NVARCHAR(1000) NULL,
    answer          NVARCHAR(MAX) NULL,
    sources_json    NVARCHAR(2000) NULL,                     -- 来源文件名列表（JSON）
    mode            VARCHAR(20)   NULL,                      -- 该轮使用的对话模式
    latency_ms      BIGINT        NULL,
    promoted        INT           NOT NULL DEFAULT 0,         -- 是否已沉淀为用例
    user_id         BIGINT        NULL,
    username        NVARCHAR(64)  NULL,
    deleted         INT           NOT NULL DEFAULT 0,
    create_time     DATETIME2     NULL,
    update_time     DATETIME2     NULL
);
