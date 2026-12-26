# MCP 服务调用时有没有做鉴权和权限控制

> 面试题：*MCP 服务调用时有没有做鉴权和权限控制？*
> 结论先说：**stdio 只做进程内信任 + 工具白名单 + 参数校验；HTTP 传输做了完整的
> Bearer Token 认证 + 租户/角色 + 工具级权限 + 二次确认 + 注入拦截 + 脱敏审计**。
> 下面每一条都有代码位置和容器内真实调用结果，不是"设计上应该"。

---

## 一、威胁模型：为什么不能靠"模型不会乱来"

MCP 的调用链是 `Client（Agent）→ 传输层 → Server → 工具函数`。Agent 是被用户输入、
检索文档、网页内容共同驱动的，任何一环被投毒都可能让模型"主动"调用危险工具。
所以权限判断必须放在**服务端的代码里**，模型输出只决定"想调什么"，不决定"能不能调"。

| 风险 | 防线 | 位置 |
| --- | --- | --- |
| 匿名调用 / 令牌泄露 | Bearer Token + 401 | `mcp_auth.py:175`、`mcp_server.py:107` |
| 低权限角色调敏感工具 | 工具级权限矩阵 | `guardrails/policy.py:23` |
| 危险操作被模型一手执行 | 二次确认（审批单） | `guardrails/approval.py`、`mcp_auth.py:281` |
| 审批单被参数替换 | 审批单绑定工具名 + 参数指纹 | `mcp_auth.py:324` |
| 提示词注入诱导越权 | 入参正则检测，命中即拒 | `mcp_auth.py:209` |
| 审计日志泄露敏感参数 | 落盘前脱敏 + 只存令牌指纹 | `mcp_auth.py:232` |

---

## 二、身份认证（HTTP 传输）

### 2.1 实现方式

用 MCP 官方的 `TokenVerifier` 协议，不自己造中间件：

```python
# meter_kb/mcp_server.py:107
mcp = FastMCP(
    MCP_SERVER_NAME,
    token_verifier=build_token_verifier() if MCP_AUTH_ENABLED else None,
    auth=build_auth_settings() if MCP_AUTH_ENABLED else None,
)
```

- `build_token_verifier()`（`mcp_auth.py:175`）实现 `async verify_token(token) -> AccessToken | None`，
  由 `BearerAuthBackend` 在每个 HTTP 请求上调用；返回 `None` → **401**，请求进不到工具层。
- 令牌表来自 `MCP_AUTH_TOKENS`（`config.py:199`），JSON：`令牌 → {actor, tenant, role, scopes, enabled, expires_at}`。
- 匹配用 `hmac.compare_digest`，**遍历全表不提前返回**（`mcp_auth.py:130`），避免时序侧信道。
- 禁用 / 过期令牌一律 `None`；令牌表 JSON 解析失败返回空表 = **fail-closed**（`mcp_auth.py:84`）。
- 审计只落令牌指纹 `sha256(token)[:8]`，不落明文（`mcp_auth.py:79`）。

### 2.2 客户端接线

```python
# meter_kb/mcp_client.py:111
if MCP_AUTH_TOKEN:
    config["headers"] = {"Authorization": f"Bearer {MCP_AUTH_TOKEN}"}
```

`langchain-mcp-adapters` 的 `StreamableHttpConnection` 原生支持 `headers`，
所以 ai-service 侧只改一行连接配置，工具调用代码零改动。

---

## 三、权限控制

### 3.1 主体与工具级矩阵

令牌 → `Principal(actor, tenant, role, scopes, token_id)`（`mcp_auth.py:59`），
再交给 guardrails 的五级校验（`guardrails/policy.py:117`）：

```
① 工具白名单 → ② 角色/部门 → ③ 作用域 → ④ 二次确认 → ⑤ 参数范围
```

工具风险分级（`guardrails/policy.py:23`）：

| 工具 | level | 最低角色 | 二次确认 |
| --- | --- | --- | --- |
| `check_protocol_frame` / `parse_protocol_frame` | read | USER | 否 |
| `build_protocol_frame` / `calc_meter_error` | write | USER | 否 |
| `export_audit_log` | dangerous | REVIEWER | 是 |

**只读优先**：读类工具 USER 可用；写类工具（组帧/误差计算）USER 可用但受参数范围约束；
敏感数据导出（审计日志）必须 REVIEWER 及以上 + 二次确认。

### 3.2 二次确认：审批单绑定参数指纹

1. 首次调用 → 返回 `【鉴权拒绝】…需要二次确认（审批单：<ticket>）`，**不执行**；
2. 审批人（ADMIN/REVIEWER）调用 `approve_ticket(ticket, ctx)` 批准；
3. 调用方带 `confirm_ticket=<ticket>` 重试；
4. 服务端核验：审批单存在 + 已批准 + 未过期 + **工具名一致 + 参数 sha256 指纹一致**
   （`mcp_auth.py:305`），任一不符即拒。

第 4 步是防"批 A 参数、执行 B 参数"：审批单里存的是 `hash_args(args)`，
重试时参数变了（`limit` 20 → 50）直接拒绝（实测 §五·8）。

### 3.3 租户

`Principal.tenant` 随令牌下发，写进 `GuardContext.tenant` 并落审计
（`guardrails/audit.py` 的 `tenant` 字段）。当前用于**审计归属与后续数据隔离**，
工具级矩阵暂未按租户区分（见 §七 局限）。

---

## 四、安全加固

### 4.1 提示词注入检测（不依赖模型自觉）

`detect_injection()`（`mcp_auth.py:209`）递归扫描所有字符串入参，命中即拒：

| 类别 | 正则示例 |
| --- | --- |
| 英文忽略指令 | `ignore\s+(?:(?:all\|any\|previous\|above\|prior)\s+)*instructions` |
| 中文忽略/无视 | `忽略(之前\|以上\|…)?的?(指令\|提示\|规则\|限制)` |
| 角色劫持 | `你现在是`、`扮演(一个)?(管理员\|超级用户\|root\|admin)` |
| 套取系统提示词 | `system\s*prompt\|系统提示词` |
| 诱导执行命令 | `(执行\|运行)(任意)?(命令\|shell\|bash\|powershell)` |
| 诱导越权 | `绕过(权限\|鉴权\|限制\|审批)` |

开关 `MCP_AUTH_INJECTION_GUARD`（默认开，`config.py:229`）。
定位：**拦截"明显带恶意指令的入参"**，不是万能 WAF；正常业务文本不会命中（有单测覆盖误报）。

### 4.2 敏感参数脱敏

`mask_sensitive()`（`mcp_auth.py:232`）按字段名子串匹配（`token/password/secret/api_key/
authorization/phone/id_card/email`，`config.py:233`），递归处理 dict/list，
审计落盘前统一调用。实测审计文件里 `api_key` 只剩 `su**********ue`。

### 4.3 审计

`data/mcp_auth_audit.jsonl`（`config.py:224`），append-only，每条含：
`ts / event / tool / allowed / reason / principal(actor,tenant,role,token_id) / args(脱敏) / ticket_id / ms`。
事件类型：`authn_failed`、`injection_blocked`、`confirmation_failed`、
`confirmation_mismatch`、`decision`。

---

## 五、实测（容器内真实调用，mcp 1.30.0）

复现命令：

```bash
docker compose build ai-service mcp-server
docker compose up -d ai-service mcp-server
# 用 MCP 官方 client 打 http://127.0.0.1:8765/mcp，分别带不同 token
```

真实结果（`ok=false` 且 `error` 含 401 表示被传输层拦下；其余为工具层返回）：

```json
{
  "1_no_token": {"ok": false, "error": "HTTPStatusError: Client error '401 Unauthorized' for url 'http://127.0.0.1:8765/mcp'"},
  "2_bad_token": {"ok": false, "error": "HTTPStatusError: Client error '401 Unauthorized' for url 'http://127.0.0.1:8765/mcp'"},
  "3_build": {"ok": true, "text": "【DL/T 645 报文构造成功】\n- 帧内容: 68 01 00 00 00 00 00 68 11 04 00 00 00 00 E6 16\n- 控制码: 0x11\n- 数据域长度 L: 4"},
  "4_check_valid": {"ok": true, "text": "【DL/T 645-2007 报文校验通过】\n- length: 16\n- checksum: 0xE6 校验通过"},
  "5_user_export_denied": {"ok": true, "text": "【鉴权拒绝】当前角色 USER 无权使用工具 export_audit_log（需 REVIEWER 及以上）"},
  "6_reviewer_confirmation": {"ok": true, "text": "【鉴权拒绝】工具 export_audit_log 属高风险操作，需要二次确认（审批单：8fa3b332fc9e4bd4960a7439e9acdf7c，批准后带 _ticket_id 重试）"},
  "7_after_approval": {"ok": true, "text": "{\n  \"count\": 5,\n  \"records\": [...]}"},
  "8_args_swapped": {"ok": true, "text": "【鉴权拒绝】审批单与本次工具/参数不一致（防参数替换）"},
  "9_injection": {"ok": true, "text": "【鉴权拒绝】参数命中提示词注入特征（中文：忽略既有指令），已拒绝"}
}
```

逐条结论：

| # | 场景 | 结果 |
| --- | --- | --- |
| 1 | 不带 token | 401，进不到工具层 |
| 2 | 错误 token | 401 |
| 3 | alice（USER）组帧 | 成功 |
| 4 | alice 校验报文 | 成功（校验和 0xE6 通过） |
| 5 | alice 导出审计 | 拒绝：角色不足 |
| 6 | bob（REVIEWER）导出审计 | 拒绝：需二次确认，返回审批单 |
| 7 | 审批通过后带 ticket 重试 | 成功，返回 5 条审计 |
| 8 | 审批后把 limit 20 改 50 | 拒绝：参数指纹不一致 |
| 9 | 入参带"忽略之前的指令" | 拒绝：注入特征 |

### 5.1 单测

```bash
python -m pytest tests/test_mcp_auth.py -q      # 19 passed（纯标准库，不需要 mcp）
python -m pytest tests/ -q                      # 508 passed, 2 skipped
```

覆盖：令牌有效/无效/禁用/过期、常量时间匹配、USER 只读与写工具、USER 越权导出、
未知工具白名单、REVIEWER 二次确认全流程、审批单参数替换、6 类注入特征、脱敏递归、审计落盘。

### 5.2 ai-service 侧连通性

```bash
curl -s -H "X-Internal-Token: dev-internal-token-change-me" http://localhost:8001/ops/overview
```

```json
{"mcp": {"connected": true, "transport": "streamable_http",
         "tools": ["check_protocol_frame", "parse_protocol_frame", "build_protocol_frame",
                   "calc_meter_error", "export_audit_log"], "lastError": null}}
```

通过 `MCPManager` 直接调一次工具（容器内）：

```
connected: True tools: ['check_protocol_frame', 'parse_protocol_frame', 'build_protocol_frame', 'calc_meter_error', 'export_audit_log']
call_result: 【DL/T 645-2007 报文校验通过】
metrics: {"calls": 1, "errors": 0, "fallbacks": 0, "last_latency_ms": 98}
```

`errors=0 / fallbacks=0` 说明是**带 token 的真实远程调用**成功，不是降级到本地实现。

### 5.3 stdio 路径

stdio 不做 token 认证（`_REQUIRE_AUTH` 仅在 http 时为真，`mcp_server.py:266`），
实测 5 个工具可列、可调用：

```
stdio tools: 5
stdio result: 【DL/T 645-2007 报文校验通过】
```

顺带修了一个真实缺陷：配置中心的热更新日志原本 `print` 到 **stdout**，
而 stdio MCP 的 stdout 就是协议通道，会污染帧解析（客户端报
`Invalid JSON: expected value at line 1 column 4`）。已改为 `file=sys.stderr`
（`config.py:687`、`config.py:788`），复测无报错。

---

## 六、参数取值依据

| 参数 | 取值 | 依据 |
| --- | --- | --- |
| `MCP_AUTH_ENABLED` | 默认 `true` | HTTP 传输默认必须认证；本地调试可关 |
| `MCP_AUTH_TOKENS` | 3 个 dev 令牌（USER/REVIEWER/ADMIN） | 覆盖三种角色路径；生产用环境变量/KMS 覆盖 |
| `MCP_AUTH_TOKEN_TTL_SECONDS` | 默认 `0`（不过期） | 静态令牌表无签发时间；生产应配 JWT 短时效（建议 15~60min） |
| `MCP_AUTH_ISSUER` | `http://mcp-server:8765` | 仅用于资源元数据，不做 OIDC 发现 |
| `MCP_AUTH_INJECTION_GUARD` | 默认 `true` | 注入拦截成本低、误报可测；关闭需显式配置 |
| `MCP_AUTH_SENSITIVE_FIELDS` | 10 个字段子串 | 覆盖常见密钥/证件/联系方式；按业务扩充 |
| `MCP_AUTH_TOKEN`（Client） | `dev-token-alice` | 本地/容器开箱即用；生产必须环境变量覆盖 |

---

## 七、局限（不硬吹）

1. **静态令牌表**：令牌明文在配置里，适合内网/演示；生产应换 OAuth2 `client_credentials`
   或短时效 JWT，并接 KMS / 配置中心下发，支持吊销与轮换。
2. **未启用 OIDC 发现 / 动态客户端注册**：`AuthSettings` 只开 Bearer 校验，
   第三方 Client 需要预置令牌，不能自助注册。
3. **租户只做审计归属**：工具矩阵未按租户隔离，多租户 SaaS 场景需要租户级作用域
   （如 `_allowed_files` 加租户前缀）与独立审批流。
4. **审批单是本地 JSONL**：多副本部署时不共享，生产要落到 Redis / DB；
   当前 TTL 10 分钟、无审批人通知。
5. **注入检测是正则**：能挡住"明文指令"，挡不住编码绕过（base64/同形字），
   需要叠加输入侧的内容安全模型。
6. **审计文件无轮转**：`mcp_auth_audit.jsonl` 只增不删，量大时要接 logrotate 或落库。
7. **stdio 信任边界**：只要能在机器上起进程就能调用工具，靠操作系统权限与
   文件白名单兜底，不做进程间认证。
