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
    must_change_password INT  NOT NULL DEFAULT 0,
    deleted     INT           NOT NULL DEFAULT 0,
    create_time DATETIME2     NULL,
    update_time DATETIME2     NULL,
    CONSTRAINT uk_sys_user_username UNIQUE (username)
);

-- 幂等加列：已存在的 sys_user 表补 must_change_password（默认口令改密标记）
IF OBJECT_ID('sys_user', 'U') IS NOT NULL AND COL_LENGTH('sys_user', 'must_change_password') IS NULL
ALTER TABLE sys_user ADD must_change_password INT NOT NULL DEFAULT 0;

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

-- ==================== 销售考核（assess_*）====================
IF OBJECT_ID('assess_period', 'U') IS NULL
CREATE TABLE assess_period (
    id          BIGINT IDENTITY(1,1) PRIMARY KEY,
    name        NVARCHAR(64)  NOT NULL,
    start_date  DATE          NOT NULL,
    end_date    DATE          NOT NULL,
    status      NVARCHAR(16)  NOT NULL DEFAULT 'OPEN',
    deleted     INT           NOT NULL DEFAULT 0,
    create_time DATETIME2     NULL,
    update_time DATETIME2     NULL
);

IF OBJECT_ID('assess_target', 'U') IS NULL
CREATE TABLE assess_target (
    id            BIGINT IDENTITY(1,1) PRIMARY KEY,
    period_id     BIGINT        NOT NULL,
    user_id       BIGINT        NOT NULL,
    metric_code   NVARCHAR(32)  NOT NULL,
    metric_name   NVARCHAR(64)  NULL,
    target_value  FLOAT         NOT NULL,
    actual_value  FLOAT         NULL,
    weight        FLOAT         NOT NULL DEFAULT 1,
    unit          NVARCHAR(16)  NULL,
    deleted       INT           NOT NULL DEFAULT 0,
    create_time   DATETIME2     NULL,
    update_time   DATETIME2     NULL
);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_assess_target_period')
CREATE INDEX idx_assess_target_period ON assess_target (period_id);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_assess_target_user')
CREATE INDEX idx_assess_target_user ON assess_target (user_id);

IF OBJECT_ID('assess_rule', 'U') IS NULL
CREATE TABLE assess_rule (
    id            BIGINT IDENTITY(1,1) PRIMARY KEY,
    name          NVARCHAR(128) NOT NULL,
    metric_code   NVARCHAR(32)  NOT NULL,
    rule_type     NVARCHAR(16)  NOT NULL DEFAULT 'LINEAR',
    config_json   NVARCHAR(MAX) NULL,
    red_line      INT           NOT NULL DEFAULT 0,
    enabled       INT           NOT NULL DEFAULT 1,
    deleted       INT           NOT NULL DEFAULT 0,
    create_time   DATETIME2     NULL,
    update_time   DATETIME2     NULL
);

IF OBJECT_ID('assess_score', 'U') IS NULL
CREATE TABLE assess_score (
    id            BIGINT IDENTITY(1,1) PRIMARY KEY,
    period_id     BIGINT        NOT NULL,
    user_id       BIGINT        NOT NULL,
    dimension     NVARCHAR(32)  NOT NULL,
    score         FLOAT         NOT NULL,
    weight        FLOAT         NOT NULL DEFAULT 1,
    final_score   FLOAT         NULL,
    rank_no       INT           NULL,
    graded_by     BIGINT        NULL,
    remark        NVARCHAR(512) NULL,
    deleted       INT           NOT NULL DEFAULT 0,
    create_time   DATETIME2     NULL,
    update_time   DATETIME2     NULL
);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_assess_score_period')
CREATE INDEX idx_assess_score_period ON assess_score (period_id);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_assess_score_user')
CREATE INDEX idx_assess_score_user ON assess_score (user_id);

IF OBJECT_ID('assess_commission', 'U') IS NULL
CREATE TABLE assess_commission (
    id            BIGINT IDENTITY(1,1) PRIMARY KEY,
    period_id     BIGINT        NOT NULL,
    user_id       BIGINT        NOT NULL,
    base_amount   FLOAT         NOT NULL DEFAULT 0,
    perf_factor   FLOAT         NOT NULL DEFAULT 1,
    commission   FLOAT         NOT NULL DEFAULT 0,
    status        NVARCHAR(16)  NOT NULL DEFAULT 'DRAFT',
    deleted       INT           NOT NULL DEFAULT 0,
    create_time   DATETIME2     NULL,
    update_time   DATETIME2     NULL
);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_assess_commission_period')
CREATE INDEX idx_assess_commission_period ON assess_commission (period_id);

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

-- ==================== 数据中台（dw_*）====================
IF OBJECT_ID('dw_metric', 'U') IS NULL
CREATE TABLE dw_metric (
    id            BIGINT IDENTITY(1,1) PRIMARY KEY,
    metric_code   NVARCHAR(32)  NOT NULL,
    metric_name   NVARCHAR(64)  NOT NULL,
    category      NVARCHAR(32)  NULL,
    unit          NVARCHAR(16)  NULL,
    caliber       NVARCHAR(512) NULL,
    source_type   NVARCHAR(16)  NULL,
    source_ref    NVARCHAR(128) NULL,
    aggregate     NVARCHAR(16)  NULL,
    enabled       INT           NOT NULL DEFAULT 1,
    deleted       INT           NOT NULL DEFAULT 0,
    create_time   DATETIME2     NULL,
    update_time   DATETIME2     NULL,
    CONSTRAINT uk_dw_metric_code UNIQUE (metric_code)
);

IF OBJECT_ID('dw_event', 'U') IS NULL
CREATE TABLE dw_event (
    id            BIGINT IDENTITY(1,1) PRIMARY KEY,
    event_name    NVARCHAR(64)  NOT NULL,
    user_id       BIGINT        NULL,
    session_id    NVARCHAR(64)  NULL,
    channel       NVARCHAR(32)  NULL,
    props_json    NVARCHAR(MAX) NULL,
    event_time    DATETIME2     NULL,
    deleted       INT           NOT NULL DEFAULT 0,
    create_time   DATETIME2     NULL
);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_dw_event_name')
CREATE INDEX idx_dw_event_name ON dw_event (event_name);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_dw_event_time')
CREATE INDEX idx_dw_event_time ON dw_event (event_time);

IF OBJECT_ID('dw_daily', 'U') IS NULL
CREATE TABLE dw_daily (
    id            BIGINT IDENTITY(1,1) PRIMARY KEY,
    stat_date     DATE          NOT NULL,
    metric_code   NVARCHAR(32)  NOT NULL,
    dimension     NVARCHAR(32)  NULL,
    dim_value     NVARCHAR(64)  NULL,
    metric_value  FLOAT         NOT NULL DEFAULT 0,
    deleted       INT           NOT NULL DEFAULT 0,
    create_time   DATETIME2     NULL,
    update_time   DATETIME2     NULL
);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_dw_daily_date')
CREATE INDEX idx_dw_daily_date ON dw_daily (stat_date);

IF OBJECT_ID('dw_report', 'U') IS NULL
CREATE TABLE dw_report (
    id            BIGINT IDENTITY(1,1) PRIMARY KEY,
    name          NVARCHAR(128) NOT NULL,
    report_type   NVARCHAR(32)  NULL,
    metric_codes  NVARCHAR(512) NULL,
    chart_type    NVARCHAR(16)  NULL,
    config_json   NVARCHAR(MAX) NULL,
    deleted       INT           NOT NULL DEFAULT 0,
    create_time   DATETIME2     NULL,
    update_time   DATETIME2     NULL
);

IF OBJECT_ID('dw_export', 'U') IS NULL
CREATE TABLE dw_export (
    id            BIGINT IDENTITY(1,1) PRIMARY KEY,
    report_id     BIGINT        NULL,
    user_id       BIGINT        NOT NULL,
    file_name     NVARCHAR(255) NULL,
    file_path     NVARCHAR(512) NULL,
    row_count     INT           NULL,
    status        NVARCHAR(16)  NOT NULL DEFAULT 'RUNNING',
    deleted       INT           NOT NULL DEFAULT 0,
    create_time   DATETIME2     NULL,
    update_time   DATETIME2     NULL
);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_dw_export_user')
CREATE INDEX idx_dw_export_user ON dw_export (user_id);

-- ==================== AI 客服增强（cs_*）====================
IF OBJECT_ID('cs_handoff', 'U') IS NULL
CREATE TABLE cs_handoff (
    id              BIGINT IDENTITY(1,1) PRIMARY KEY,
    conversation_id BIGINT        NOT NULL,
    user_id         BIGINT        NOT NULL,
    reason          NVARCHAR(255) NULL,
    status          NVARCHAR(16)  NOT NULL DEFAULT 'QUEUED',
    queue_level     INT           NOT NULL DEFAULT 0,
    agent_id        BIGINT        NULL,
    agent_name      NVARCHAR(64)  NULL,
    accept_time     DATETIME2     NULL,
    end_time        DATETIME2     NULL,
    deleted         INT           NOT NULL DEFAULT 0,
    create_time     DATETIME2     NULL,
    update_time     DATETIME2     NULL
);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_cs_handoff_status')
CREATE INDEX idx_cs_handoff_status ON cs_handoff (status);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_cs_handoff_conv')
CREATE INDEX idx_cs_handoff_conv ON cs_handoff (conversation_id);

IF OBJECT_ID('cs_satisfaction', 'U') IS NULL
CREATE TABLE cs_satisfaction (
    id              BIGINT IDENTITY(1,1) PRIMARY KEY,
    conversation_id BIGINT        NOT NULL,
    user_id         BIGINT        NOT NULL,
    score           INT           NOT NULL,
    tag             NVARCHAR(64)  NULL,
    comment         NVARCHAR(512) NULL,
    deleted         INT           NOT NULL DEFAULT 0,
    create_time     DATETIME2     NULL,
    update_time     DATETIME2     NULL
);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_cs_sat_conv')
CREATE INDEX idx_cs_sat_conv ON cs_satisfaction (conversation_id);

IF OBJECT_ID('cs_tag', 'U') IS NULL
CREATE TABLE cs_tag (
    id              BIGINT IDENTITY(1,1) PRIMARY KEY,
    conversation_id BIGINT        NOT NULL,
    tag_name        NVARCHAR(32)  NOT NULL,
    created_by      BIGINT        NULL,
    deleted         INT           NOT NULL DEFAULT 0,
    create_time     DATETIME2     NULL,
    update_time     DATETIME2     NULL
);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_cs_tag_conv')
CREATE INDEX idx_cs_tag_conv ON cs_tag (conversation_id);

IF OBJECT_ID('cs_qc_rule', 'U') IS NULL
CREATE TABLE cs_qc_rule (
    id            BIGINT IDENTITY(1,1) PRIMARY KEY,
    name          NVARCHAR(128) NOT NULL,
    rule_type     NVARCHAR(32)  NOT NULL,
    keywords      NVARCHAR(MAX) NULL,
    score         FLOAT         NOT NULL DEFAULT 0,
    enabled       INT           NOT NULL DEFAULT 1,
    deleted       INT           NOT NULL DEFAULT 0,
    create_time   DATETIME2     NULL,
    update_time   DATETIME2     NULL
);

IF OBJECT_ID('cs_qc_record', 'U') IS NULL
CREATE TABLE cs_qc_record (
    id              BIGINT IDENTITY(1,1) PRIMARY KEY,
    conversation_id BIGINT        NOT NULL,
    message_id      BIGINT        NULL,
    rule_id         BIGINT        NULL,
    rule_name       NVARCHAR(128) NULL,
    hit_content     NVARCHAR(512) NULL,
    deduct_score    FLOAT         NOT NULL DEFAULT 0,
    status          NVARCHAR(16)  NOT NULL DEFAULT 'PENDING',
    reviewed_by     BIGINT        NULL,
    deleted         INT           NOT NULL DEFAULT 0,
    create_time     DATETIME2     NULL,
    update_time     DATETIME2     NULL
);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_cs_qc_conv')
CREATE INDEX idx_cs_qc_conv ON cs_qc_record (conversation_id);

-- ==================== 素材管理增强（mat_*）====================
IF OBJECT_ID('mat_tag', 'U') IS NULL
CREATE TABLE mat_tag (
    id          BIGINT IDENTITY(1,1) PRIMARY KEY,
    tag_name    NVARCHAR(32)  NOT NULL,
    tag_type    NVARCHAR(16)  NULL,
    deleted     INT           NOT NULL DEFAULT 0,
    create_time DATETIME2     NULL,
    update_time DATETIME2     NULL,
    CONSTRAINT uk_mat_tag_name UNIQUE (tag_name)
);

IF OBJECT_ID('mat_asset_tag', 'U') IS NULL
CREATE TABLE mat_asset_tag (
    id          BIGINT IDENTITY(1,1) PRIMARY KEY,
    asset_id    BIGINT        NOT NULL,
    tag_id      BIGINT        NOT NULL,
    create_time DATETIME2     NULL
);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_mat_asset_tag_asset')
CREATE INDEX idx_mat_asset_tag_asset ON mat_asset_tag (asset_id);

IF OBJECT_ID('mat_grant', 'U') IS NULL
CREATE TABLE mat_grant (
    id            BIGINT IDENTITY(1,1) PRIMARY KEY,
    asset_id      BIGINT        NOT NULL,
    grantee_type  NVARCHAR(16)  NOT NULL,
    grantee_id    BIGINT        NULL,
    permission    NVARCHAR(16)  NOT NULL DEFAULT 'VIEW',
    expire_time   DATETIME2     NULL,
    deleted       INT           NOT NULL DEFAULT 0,
    create_time   DATETIME2     NULL,
    update_time   DATETIME2     NULL
);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_mat_grant_asset')
CREATE INDEX idx_mat_grant_asset ON mat_grant (asset_id);

IF OBJECT_ID('mat_generate', 'U') IS NULL
CREATE TABLE mat_generate (
    id            BIGINT IDENTITY(1,1) PRIMARY KEY,
    asset_id      BIGINT        NULL,
    prompt        NVARCHAR(MAX) NULL,
    gen_type      NVARCHAR(32)  NULL,
    model         NVARCHAR(64)  NULL,
    user_id       BIGINT        NOT NULL,
    status        NVARCHAR(16)  NOT NULL DEFAULT 'SUCCESS',
    result_text   NVARCHAR(MAX) NULL,
    deleted       INT           NOT NULL DEFAULT 0,
    create_time   DATETIME2     NULL,
    update_time   DATETIME2     NULL
);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_mat_generate_user')
CREATE INDEX idx_mat_generate_user ON mat_generate (user_id);

-- ==================== MCP 注册中心（mcp_*）====================
IF OBJECT_ID('mcp_registry', 'U') IS NULL
CREATE TABLE mcp_registry (
    id              BIGINT IDENTITY(1,1) PRIMARY KEY,
    server_name     NVARCHAR(64)  NOT NULL,
    display_name    NVARCHAR(128) NULL,
    transport       NVARCHAR(16)  NOT NULL DEFAULT 'stdio',
    endpoint        NVARCHAR(512) NULL,
    command         NVARCHAR(255) NULL,
    args_json       NVARCHAR(MAX) NULL,
    protocol_version NVARCHAR(16) NULL,
    auth_type       NVARCHAR(16)  NOT NULL DEFAULT 'NONE',
    auth_ref        NVARCHAR(255) NULL,
    tool_count      INT           NOT NULL DEFAULT 0,
    enabled         INT           NOT NULL DEFAULT 1,
    deleted         INT           NOT NULL DEFAULT 0,
    create_time     DATETIME2     NULL,
    update_time     DATETIME2     NULL,
    CONSTRAINT uk_mcp_registry_name UNIQUE (server_name)
);

IF OBJECT_ID('mcp_call_log', 'U') IS NULL
CREATE TABLE mcp_call_log (
    id            BIGINT IDENTITY(1,1) PRIMARY KEY,
    server_name   NVARCHAR(64)  NOT NULL,
    tool_name     NVARCHAR(64)  NOT NULL,
    arguments     NVARCHAR(MAX) NULL,
    success       INT           NOT NULL DEFAULT 1,
    latency_ms    BIGINT        NULL,
    error_msg     NVARCHAR(512) NULL,
    caller        NVARCHAR(64)  NULL,
    create_time   DATETIME2     NULL
);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_mcp_call_server')
CREATE INDEX idx_mcp_call_server ON mcp_call_log (server_name);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_mcp_call_time')
CREATE INDEX idx_mcp_call_time ON mcp_call_log (create_time);

-- ==================== Agent 集群（cluster_*）====================
IF OBJECT_ID('cluster_node', 'U') IS NULL
CREATE TABLE cluster_node (
    id            BIGINT IDENTITY(1,1) PRIMARY KEY,
    node_code     NVARCHAR(64)  NOT NULL,
    node_name     NVARCHAR(128) NULL,
    agent_role    NVARCHAR(32)  NULL,
    endpoint      NVARCHAR(255) NULL,
    version       NVARCHAR(32)  NULL,
    weight        INT           NOT NULL DEFAULT 100,
    status        NVARCHAR(16)  NOT NULL DEFAULT 'UP',
    last_heartbeat DATETIME2    NULL,
    tool_names    NVARCHAR(MAX) NULL,
    tags          NVARCHAR(255) NULL,
    deleted       INT           NOT NULL DEFAULT 0,
    create_time   DATETIME2     NULL,
    update_time   DATETIME2     NULL,
    CONSTRAINT uk_cluster_node_code UNIQUE (node_code)
);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_cluster_node_role')
CREATE INDEX idx_cluster_node_role ON cluster_node (agent_role);

IF OBJECT_ID('cluster_route', 'U') IS NULL
CREATE TABLE cluster_route (
    id            BIGINT IDENTITY(1,1) PRIMARY KEY,
    route_key     NVARCHAR(64)  NOT NULL,
    strategy       NVARCHAR(16)  NOT NULL DEFAULT 'ROUND_ROBIN',
    enable_fallback INT          NOT NULL DEFAULT 1,
    fallback_role NVARCHAR(32)  NULL,
    enabled       INT           NOT NULL DEFAULT 1,
    deleted       INT           NOT NULL DEFAULT 0,
    create_time   DATETIME2     NULL,
    update_time   DATETIME2     NULL
);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_cluster_route_key')
CREATE INDEX idx_cluster_route_key ON cluster_route (route_key);

IF OBJECT_ID('cluster_call_log', 'U') IS NULL
CREATE TABLE cluster_call_log (
    id            BIGINT IDENTITY(1,1) PRIMARY KEY,
    route_key     NVARCHAR(64)  NULL,
    task          NVARCHAR(MAX) NULL,
    node_code     NVARCHAR(64)  NULL,
    agent_role    NVARCHAR(32)  NULL,
    strategy      NVARCHAR(16)  NULL,
    success       INT           NOT NULL DEFAULT 1,
    latency_ms    BIGINT        NULL,
    error_msg     NVARCHAR(512) NULL,
    create_time   DATETIME2     NULL
);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_cluster_call_route')
CREATE INDEX idx_cluster_call_route ON cluster_call_log (route_key);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_cluster_call_node')
CREATE INDEX idx_cluster_call_node ON cluster_call_log (node_code);
