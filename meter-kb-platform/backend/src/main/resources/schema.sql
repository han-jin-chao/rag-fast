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
    case_code            VARCHAR(32)    NULL,                -- 用例编号，如 EVT-ERR-0001
    category             NVARCHAR(32)   NULL,                -- 分类：功能/性能/安全/边界/回归/合规
    priority             VARCHAR(8)     NULL,                -- 优先级：P0/P1/P2
    precondition         NVARCHAR(500)  NULL,                -- 前置条件
    acceptance_criteria  NVARCHAR(1000) NULL,                -- 验收标准
    owner                NVARCHAR(50)   NULL,                -- 负责人
    tags                 NVARCHAR(500)  NULL,                -- 标签，逗号分隔
    difficulty           VARCHAR(16)    NULL,                -- easy/medium/hard
    test_type            NVARCHAR(32)   NULL,                -- 单元/集成/E2E/评测
    version              VARCHAR(32)    NULL,                -- 用例版本
    status               VARCHAR(16)    NOT NULL DEFAULT 'active',  -- active/deprecated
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

-- ==================== 设备通讯 ====================

-- 设备协议：由设备说明书解析出的帧结构定义（字段布局 / 字节序 / 校验）
IF OBJECT_ID('device_protocol', 'U') IS NULL
CREATE TABLE device_protocol (
    id          BIGINT        IDENTITY(1,1) PRIMARY KEY,
    name        NVARCHAR(128) NOT NULL,
    doc_name    NVARCHAR(256) NULL,                          -- 来源说明书文件名
    transport   VARCHAR(20)   NOT NULL DEFAULT 'SERIAL',     -- SERIAL / TCP
    spec        NVARCHAR(MAX) NULL,                          -- 帧结构定义 JSON
    status      VARCHAR(20)   NOT NULL DEFAULT 'ENABLED',    -- DRAFT / ENABLED
    remark      NVARCHAR(500) NULL,
    deleted     INT           NOT NULL DEFAULT 0,
    create_time DATETIME2     NULL,
    update_time DATETIME2     NULL
);

-- 设备通道：报文收发的物理串口或内置模拟器
IF OBJECT_ID('device_channel', 'U') IS NULL
CREATE TABLE device_channel (
    id          BIGINT        IDENTITY(1,1) PRIMARY KEY,
    name        NVARCHAR(128) NOT NULL,
    protocol_id BIGINT        NULL,
    port        NVARCHAR(64)  NULL,                           -- COM3 / SIMULATOR
    baud_rate   INT           NOT NULL DEFAULT 9600,
    data_bits   INT           NOT NULL DEFAULT 8,
    stop_bits   INT           NOT NULL DEFAULT 1,
    parity      VARCHAR(10)   NOT NULL DEFAULT 'NONE',
    timeout_ms  INT           NOT NULL DEFAULT 1000,
    status      INT           NOT NULL DEFAULT 0,             -- 0 关闭 / 1 打开
    simulated   INT           NOT NULL DEFAULT 0,
    deleted     INT           NOT NULL DEFAULT 0,
    create_time DATETIME2     NULL,
    update_time DATETIME2     NULL
);

-- 设备测试方案：按序执行的发送报文步骤
IF OBJECT_ID('device_test_plan', 'U') IS NULL
CREATE TABLE device_test_plan (
    id          BIGINT        IDENTITY(1,1) PRIMARY KEY,
    name        NVARCHAR(128) NOT NULL,
    protocol_id BIGINT        NULL,
    channel_id  BIGINT        NULL,
    steps       NVARCHAR(MAX) NULL,                          -- 步骤 JSON 数组
    step_count  INT           NOT NULL DEFAULT 0,
    remark      NVARCHAR(500) NULL,
    deleted     INT           NOT NULL DEFAULT 0,
    create_time DATETIME2     NULL,
    update_time DATETIME2     NULL
);

-- 设备测试执行批次
IF OBJECT_ID('device_test_run', 'U') IS NULL
CREATE TABLE device_test_run (
    id          BIGINT        IDENTITY(1,1) PRIMARY KEY,
    plan_id     BIGINT        NULL,
    plan_name   NVARCHAR(128) NULL,
    status      VARCHAR(20)   NOT NULL DEFAULT 'RUNNING',    -- RUNNING/DONE/FAILED/STOPPED
    total       INT           NOT NULL DEFAULT 0,
    passed      INT           NOT NULL DEFAULT 0,
    failed      INT           NOT NULL DEFAULT 0,
    error_msg   NVARCHAR(2000) NULL,
    started_at  DATETIME2     NULL,
    ended_at    DATETIME2     NULL,
    deleted     INT           NOT NULL DEFAULT 0,
    create_time DATETIME2     NULL,
    update_time DATETIME2     NULL
);

-- 断点续跑需要记住原始通道，否则只能用方案默认通道，可能跑错设备
IF COL_LENGTH('device_test_run', 'channel_id') IS NULL
ALTER TABLE device_test_run ADD channel_id BIGINT NULL;

-- 设备测试步骤结果
IF OBJECT_ID('device_test_step_result', 'U') IS NULL
CREATE TABLE device_test_step_result (
    id           BIGINT        IDENTITY(1,1) PRIMARY KEY,
    run_id       BIGINT        NULL,
    step_index   INT           NOT NULL DEFAULT 0,
    step_name    NVARCHAR(256) NULL,
    request_hex  NVARCHAR(MAX) NULL,
    response_hex NVARCHAR(MAX) NULL,
    passed       INT           NULL,                          -- 1 通过 / 0 失败
    latency_ms   BIGINT        NULL,
    message      NVARCHAR(2000) NULL,
    deleted      INT           NOT NULL DEFAULT 0,
    create_time  DATETIME2     NULL,
    update_time  DATETIME2     NULL
);

-- ============================================================================
-- SaaS 集成中心：飞书 / 企业微信 / 钉钉 / 通用 Webhook 渠道接入与推送审计
-- ============================================================================
IF OBJECT_ID('[saas_integration]', 'U') IS NULL
CREATE TABLE [saas_integration] (
    id               BIGINT IDENTITY(1,1) PRIMARY KEY,
    name             NVARCHAR(128) NOT NULL,                  -- 渠道名称
    provider         NVARCHAR(32)  NOT NULL,                  -- FEISHU/WECHAT_WORK/DINGTALK/GENERIC
    base_url         NVARCHAR(255) NULL,                      -- 开放平台域名，Lark 国际版可改
    webhook_url      NVARCHAR(500) NULL,                      -- 自定义机器人 Webhook
    app_id           NVARCHAR(128) NULL,                      -- 飞书自建应用 App ID
    app_secret       NVARCHAR(255) NULL,
    secret           NVARCHAR(255) NULL,                      -- 加签密钥
    receive_id       NVARCHAR(128) NULL,                      -- 群 chat_id / open_id
    enabled          INT           NOT NULL DEFAULT 1,        -- 1 启用 / 0 停用
    status           NVARCHAR(20)  NULL,                      -- ONLINE/OFFLINE/UNVERIFIED
    last_verified_at DATETIME2     NULL,
    remark           NVARCHAR(500) NULL,
    deleted          INT           NOT NULL DEFAULT 0,
    create_time      DATETIME2     NULL,
    update_time      DATETIME2     NULL
);

IF OBJECT_ID('[saas_message_log]', 'U') IS NULL
CREATE TABLE [saas_message_log] (
    id                BIGINT IDENTITY(1,1) PRIMARY KEY,
    integration_id    BIGINT        NOT NULL,
    integration_name  NVARCHAR(128) NULL,
    provider          NVARCHAR(32)  NULL,
    scene             NVARCHAR(32)  NULL,                     -- DEVICE_ALARM/DEVICE_REPORT/ANALYSIS/MANUAL
    title             NVARCHAR(300) NULL,
    content           NVARCHAR(MAX) NULL,
    status            NVARCHAR(20)  NULL,                     -- SUCCESS/FAILED
    cost_ms           BIGINT        NULL,
    response          NVARCHAR(1000) NULL,
    error_msg         NVARCHAR(1000) NULL,
    deleted           INT           NOT NULL DEFAULT 0,
    create_time       DATETIME2     NULL,
    update_time       DATETIME2     NULL
);

-- ==================== 评测中心：企业级用例字段（编号/分类/优先级/验收标准/负责人/版本/状态） ====================
IF COL_LENGTH('eval_case','case_code') IS NULL
ALTER TABLE eval_case ADD case_code VARCHAR(32) NULL;
IF COL_LENGTH('eval_case','category') IS NULL
ALTER TABLE eval_case ADD category NVARCHAR(32) NULL;
-- category 仅存放 ASCII 分类码（knowledge/calc/fault/protocol...），无需做 VARCHAR→NVARCHAR 修正；
-- 历史库若已建 idx_eval_case_category，保持索引即可。
IF COL_LENGTH('eval_case','priority') IS NULL
ALTER TABLE eval_case ADD priority VARCHAR(8) NULL;
IF COL_LENGTH('eval_case','precondition') IS NULL
ALTER TABLE eval_case ADD precondition NVARCHAR(500) NULL;
IF COL_LENGTH('eval_case','acceptance_criteria') IS NULL
ALTER TABLE eval_case ADD acceptance_criteria NVARCHAR(1000) NULL;
IF COL_LENGTH('eval_case','owner') IS NULL
ALTER TABLE eval_case ADD owner NVARCHAR(50) NULL;
IF COL_LENGTH('eval_case','tags') IS NULL
ALTER TABLE eval_case ADD tags NVARCHAR(500) NULL;
IF COL_LENGTH('eval_case','difficulty') IS NULL
ALTER TABLE eval_case ADD difficulty VARCHAR(16) NULL;
IF COL_LENGTH('eval_case','test_type') IS NULL
ALTER TABLE eval_case ADD test_type NVARCHAR(32) NULL;
IF EXISTS (SELECT 1 FROM sys.columns WHERE object_id = OBJECT_ID('eval_case') AND name = 'test_type' AND system_type_id = 167)
ALTER TABLE eval_case ALTER COLUMN test_type NVARCHAR(32) NULL;
IF COL_LENGTH('eval_case','version') IS NULL
ALTER TABLE eval_case ADD version VARCHAR(32) NULL;
IF COL_LENGTH('eval_case','status') IS NULL
ALTER TABLE eval_case ADD status VARCHAR(16) NOT NULL DEFAULT 'active';

IF NOT EXISTS (SELECT * FROM sys.indexes WHERE name = 'idx_eval_case_code' AND object_id = OBJECT_ID('eval_case'))
CREATE INDEX idx_eval_case_code ON eval_case (case_code);
IF NOT EXISTS (SELECT * FROM sys.indexes WHERE name = 'idx_eval_case_category' AND object_id = OBJECT_ID('eval_case'))
CREATE INDEX idx_eval_case_category ON eval_case (category);
IF NOT EXISTS (SELECT * FROM sys.indexes WHERE name = 'idx_eval_case_priority' AND object_id = OBJECT_ID('eval_case'))
CREATE INDEX idx_eval_case_priority ON eval_case (priority);
