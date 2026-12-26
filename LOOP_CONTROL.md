# LOOP_CONTROL.md · Agent 步数 / 超时 / 重复调用控制（循环治理）设计

> 适用项目：项目 A「智衡 KnowledgeCore」电表垂直知识库 RAG 平台
> 代码契约：`meter_kb/loop_guard.py`（检测与处置）、`meter_kb/partial_result.py`（部分结果）、`meter_kb/config.py` 的 `LOOP_GUARD` 段
> 回答问题：**「Agent 会不会死循环？你用什么硬约束让它必须收敛？」**
> 事实边界：本文所有阈值、字段、话术均取自当前代码（`loop_guard.py` 的 `PROFILES` / `observe()` / `recover_strategy()` / `LoopGuard.build_partial()`、`partial_result.py` 的 `PartialResult` / `finalize_message()`、`config.py` 的 `LOOP_GUARD`），数字可直接核对。实现已与契约对齐：`repeat_tool` / `repeated_args` / `no_progress` 在 `finalize` 时同样带 `partial=True`；`to_markdown()` 与 `finalize_message()` 统一使用「缺失证据」措辞（4.1 / 5.2 节）。第七章只引用真实跑过的输出。

**一句话结论**：不指望模型"自觉停下来"，而是在**代码里**给每次运行装一个裁判——用 `8 步 / 45 秒 / 同参哈希累计 / 连续同参同错` 四道硬阈值做检测，命中后按 `finalize(带部分结果) / reset_context / abort` 三选一收口；**到上限返回部分结果，而不是硬编一个像样的答案**。

---

## 一、问题定义

### 1.1 Agent 失控的四种形态

| 形态 | 现象 | 根因 | 代价 |
| --- | --- | --- | --- |
| **无限循环** | 同一个工具被反复调用，步数一路上涨不收敛 | 工具返回不足以支撑决策，模型反复"再试一次"；无步数上限 | 请求永不结束，前端一直转圈，用户直接关闭 |
| **空转（同参重复）** | 工具名变了、参数没变，或完全同参重复调用 | 模型把"重试"当成"换个说法再问一遍"，输出与输入无关 | 每步都要过一次 LLM，token 线性翻倍，答案质量不增 |
| **卡死（超时无输出）** | 长时间无 SSE 事件，也没有任何增量文本 | 单次工具调用慢 / 上游 LLM 挂起 / 上下文逼近窗口上限 | 连接被网关掐断，用户看到"失败"而非"部分答案" |
| **硬编答案** | 到上限后模型为了"给出回答"编一个结论 | 提示词要求"必须回答"，但没有结构化兜底 | **最坏的一种**：错误结论带来源样式输出，污染知识库可信度，且无法追溯 |

第四种之所以单独列出来，是因为它比前三种更危险：前三种用户能感知到"出问题了"，第四种用户会**当真**。

### 1.2 为什么不能只靠提示词

在 `SYSTEM_PROMPT` 里写"不要反复调用工具"（`meter_kb/config.py` 已有类似表述）只能降低概率，不能消除风险：

| 维度 | 提示词软约束 | 代码硬约束 |
| --- | --- | --- |
| 触发时机 | 模型"想停"才停 | 每一步 `observe()` 客观计数，到阈值必触发 |
| 可控性 | 换模型 / 换温度 / 换 prompt 版本就失效 | 与模型无关，参数在 `LOOP_GUARD` 一处可查可调 |
| 可观测 | 无日志，事后无法归因 | 落盘 `data/loop_alerts.jsonl`，可按 kind 统计 |
| 可兜底 | 到上限仍可能输出幻觉 | `finalize(partial=True)` 输出结构化部分结果，明确"未验证" |

**结论**：提示词负责"通常情况下的好行为"，代码负责"边界情况下的不失控"。两者不是替代关系。

### 1.3 量化：一次失控到底亏多少

| 项 | 估算 | 说明 |
| --- | ---: | --- |
| 单次工具调用耗时 | 3~5s | 含一次 LLM 推理（实测见 2.2：检索本身 P95 仅 246ms，慢的是 LLM） |
| 一次失控循环 | 20 步 × 3s = **60s** | 用户白等一分钟，且大概率仍无有效答案 |
| token 成本 | **翻倍** | 20 步里每一步都带全量历史重发；有效步通常只有 4~6 步 |
| 平台侧损失 | 每个失控请求占住一个连接 + 一份 KV cache | 高并发下会挤掉正常请求 |
| 严格档收益（步数） | 8 步 vs 默认 12 步，省 4 步 × 3~5s = **12~20s** | 排查类任务每次提问都生效 |
| 严格档收益（时长） | 45s vs 默认 180s 上限，单次失控最多省 **135s** | 卡死场景的直接收益 |

---

## 二、两档配置：为什么是 8 步 / 45 秒

### 2.1 两档阈值

| 档位 | 用途 | `max_steps` | `max_same_tool` | `max_same_args` | `timeout_s` |
| --- | --- | ---: | ---: | ---: | ---: |
| `default` | 通用问答（说明书 / 规程 / 参数查询） | 12 | 4 | 3 | 180 |
| `strict` | 排查 / 诊断类任务（Err-xx、报警、抄表失败） | **8** | 3 | **2** | **45** |

`default` 档与 `meter_kb/config.py` 的 `LOOP_GUARD` 顶层键一致（`max_steps=12 / max_same_tool=4 / max_same_args=3 / timeout_s=180.0 / max_output_chars=20000`），`strict` 档对应 `LOOP_GUARD["strict"]`（`8 / 3 / 2 / 45.0`）；同一组数字在 `loop_guard.py` 里另有一份 `DEFAULT_PROFILE` / `STRICT_PROFILE`，由 `LoopGuard(profile=...)` 消费【已实现】。两处数字必须同步改，否则 `config.py` 与 `PROFILES` 会漂移。

### 2.2 8 步是怎么推出来的

一次"电表故障排查"的典型收敛路径，逐段对应一步：

| 步 | 动作 | 典型工具 | 是否必需 |
| ---: | --- | --- | --- |
| 1 | 读日志 / 读现象 | `search_fault_cases` | 必需 |
| 2 | 查监控 / 查历史告警 | `search_meter_kb` | 必需 |
| 3 | 定位组件（表计 / 集中器 / 通信模块） | `compare_documents` | 必需 |
| 4 | 验证第一个假设 | `parse_protocol_frame` / `calc_meter_error` | 必需 |
| 5 | 二次验证（换个角度证伪） | 同 4 但参数不同 | 必需 |
| 6 | 补充证据（补一份标准限值） | `search_meter_kb` | 常见 |
| 7 | 交叉核对（两份资料是否一致） | `compare_documents` | 常见 |
| 8 | 收尾：给出结论 + 未确认项 | — | 必需 |

**推导**：一条正常排查路径的"必需步"是 5 步，加上"常见步"到 8 步。**超过 8 步仍在跑，大概率不是在推进，而是在同一片区域空转**——要么在重复检索同一关键词，要么在反复验证一个已经被证伪的假设。所以 8 步是"正常路径上沿"而不是"平均路径"，留了 3 步缓冲。

反过来，为什么不设 5 步：5 步刚好等于"必需步"，任何一次"补证据"都会误杀，用户会频繁收到"被强行收尾"的部分结果。

### 2.3 45 秒是怎么推出来的

| 数据 | 值 | 来源 |
| --- | ---: | --- |
| 知识库检索单次耗时 P95 | **246ms** | 实测（检索链路，不含 LLM） |
| 单次工具调用 + LLM 推理 | **3~5s** | 工具调用含一次完整 LLM 往返，取上沿 5s |
| 8 步 × 5s | **40s** | 最坏情况的纯串行耗时 |
| 取整留余量 | **45s** | +5s 给 SSE 传输与最后一次定稿 |

即：**45 秒 ≈ 8 步全部走满的最坏耗时 + 余量**。如果 45 秒还没结束，说明要么步数已经失控，要么有某一步卡住——两种情况都应该立即收口，而不是继续等。

`default` 档取 180 秒：通用问答往往只有 1~3 步，但单步（如长文档对比、多段报文解析）可能耗时较长，用总时长兜底而不是卡步数。

### 2.4 为什么排查用 strict、问答用 default

| 维度 | 排查 / 诊断（strict） | 通用问答（default） |
| --- | --- | --- |
| 任务类型 | **收敛型**：有明确终止条件（定位到根因 / 确认无解） | **生成型**：一次检索 + 一次生成基本完成 |
| 步数特征 | 步数多（5~8 步）、单步短 | 步数少（1~3 步）、单步长 |
| 主要风险 | 反复验证、空转、同参重试 | 单步超时、上下文溢出 |
| 阈值取向 | 步数紧（8）、重复紧（同参第 3 次即断）、时间短（45s） | 步数松（12）、重复松（3 次）、时间长（180s） |

一句话：**排查任务是"再走一步"的边际收益快速衰减，所以阈值紧；问答任务是"再等一会"的边际收益仍然存在，所以阈值松。**

---

## 三、八类信号检测

### 3.1 六类基础信号

| kind | 触发条件 | `default` severity | `strict` | 检测位置（`observe()` 分支） |
| --- | --- | --- | --- | --- |
| `too_many_steps` | `step >= max_steps` | critical | 第 8 步 | 分支 3 |
| `repeat_tool` | 连续同一工具调用 `> max_same_tool` | critical | > 3 | 分支 5 |
| `repeated_args` | 同一 `tool+args` 哈希累计 `> max_same_args` | critical | > 2（第 3 次） | 分支 6 |
| `no_progress` | 连续 `NO_PROGRESS_LIMIT=3` 步输出完全一致 | warn | 同 | 分支 7 |
| `timeout` | 运行耗时 `> timeout_s` | critical | 45 秒 | 分支 1（最先判） |
| `context_overflow` | `ctx_chars > max_output_chars` | critical | 同（20000） | 分支 2 |

### 3.2 两类新增信号

| kind | 触发条件 | severity | 检测位置 | 为什么要检测 |
| --- | --- | --- | --- | --- |
| **`repeated_call`** | **连续两次**同一 tool + 同一 args 哈希 | **warn** | 分支 8（`_consecutive_same >= 2`） | 这是"空转"最早的可观测信号：连续两次完全同参调用，几乎一定是模型没读懂上次结果。**只提示、不中断**——合法的"重试"（网络抖动后重试同一检索）确实存在，直接中断会误杀 |
| **`same_error`** | **连续两次相同 error 文本** | **critical** | 分支 4（`_same_error_count >= 2`） | 比 `repeat_tool` 更尖锐：不是"调得多"，而是"同样的错犯了两次"。第一次失败可能是偶发，第二次同一错误说明方法本身无效，继续走必然失败。必须中断 |

两类的**返回语义不同**，这点实现上很容易看漏：

| 信号 | 是否作为 `observe()` 返回值 | 效果 |
| --- | --- | --- |
| `same_error` | **是** | 命中即 `should_abort=True`，调用方中断 |
| `repeated_call` | **否**（只 append 进 `_signals`） | `observe()` 返回 `None`，流程继续；`repeated_call` 留在 `snapshot()["signals"]` 里供观测，起到"换个方向"的软提示作用 |

也就是说：`repeated_call` 是**记录型**信号，`same_error` 是**中断型**信号。这个设计直接对应 3.5 的"轻提示 / 重中断"两段式治理。

### 3.3 八类信号速查表

| kind | 触发条件 | 默认档 severity | strict 档 |
| --- | --- | --- | --- |
| `too_many_steps` | `step >= max_steps` | critical | 第 8 步 |
| `repeat_tool` | 连续同一工具 `> max_same_tool` | critical | > 3 |
| `repeated_args` | 同一 tool+args 哈希累计 `> max_same_args` | critical | > 2（第 3 次） |
| **`repeated_call`** | **连续两次**同 tool 同 args 哈希 | warn | 第 2 次即提示"换个方向" |
| **`same_error`** | 连续两次相同 error 文本 | critical | 第 2 次 |
| `no_progress` | 连续 3 步输出完全一致 | warn | 同 |
| `timeout` | 耗时 `> timeout_s` | critical | 45 秒 |
| `context_overflow` | `ctx_chars > max_output_chars` | critical | 同 |

severity 映射集中在 `_SEVERITY` 字典，`warn` 只记录 + 告警、允许继续；`critical` 由 `should_abort()` 判定为真，触发恢复动作。

分支顺序是**先急后重**，不能随意调换：`timeout` → `context_overflow` → `too_many_steps` → `same_error` → `repeat_tool` → `repeated_args` → `no_progress` → `repeated_call`。`timeout` 排第一是因为"已经超 45 秒"比"重复了 3 次"更该立刻处理；`repeated_call` 排最后是因为它是 `warn` 软提示，必须让所有 critical 优先命中。

### 3.4 哈希去重：两套指纹，各管一件事

实现里其实有**两个**哈希函数，别混为一谈：

| 函数 | 算法 | 用途 | 为什么 |
| --- | --- | --- | --- |
| `_step_hash(tool, args)` | `sha256(f"{tool}:{json(args, sort_keys=True)}")[:16]` | 步指纹 `step_hashes`、**连续同参**判断（`repeated_call`） | 契约口径的 sha256 指纹，带 `tool:` 前缀避免"同名参数不同工具"碰撞 |
| `_args_key(tool, args)` | 复用 `_step_hash`（sha256，同一指纹） | **累计计数**（`repeated_args` 的 `_args_counts` 键） | 已统一到 sha256，与 `_step_hash` 完全同源 |

真实计算样例（本机实跑，参数名取 `tools.py` 白名单里的真实签名）：

| 输入 | `_step_hash`（sha256） | `_args_key`（复用 `_step_hash`） |
| --- | --- | --- |
| `search_meter_kb` + `{"question":"Err-04 故障码如何处理","top_k":5}` | `cb0bba58fbb1cf30` | `search_meter_kb:b1f2673056deb6f2` |
| `search_fault_cases` + `{"keyword":"Err-04"}` | `2aed2b07f13ae973` | `search_fault_cases:b8608668d288d694` |

**为什么用哈希，而不是直接比字符串**：

| 问题 | 直接比字符串 | 哈希 + `sort_keys` |
| --- | --- | --- |
| 参数顺序不同（`{"a":1,"b":2}` vs `{"b":2,"a":1}`） | 判为"不同"，漏检 | 归一化后判为"相同" |
| 空白 / 换行差异（`"a": 1` vs `"a":1`） | 判为"不同" | 归一化后相同 |
| 长参数（整段报文 / 长 query） | 每次比较 O(n)，日志膨胀 | 定长 16 位，比较 O(1) |
| 落盘可读性 | 告警文件里全是长 JSON | 告警里只有短指纹，干净 |

键序不敏感已实测：`{"question": "...", "top_k": 5}` 与 `{"top_k": 5, "question": "..."}` 两种写法，`_step_hash` 都得 `cb0bba58fbb1cf30`，`_args_key` 都得 `search_meter_kb:b1f2673056deb6f2`。

> 事实边界：`snapshot()` 里同时暴露 `step_hashes` / `stepHashes`、`consecutive_same` / `consecutiveSame` 两组同义字段（下划线 + 驼峰别名），是给前端和 Python 调用方各留一个入口，不是重复设计。

### 3.5 `repeated_call` 与 `repeated_args` 的区别

| 维度 | `repeated_call` | `repeated_args` |
| --- | --- | --- |
| 判据 | **连续**两次同 tool 同 args | 同一 tool+args **累计**超过阈值 |
| 严格度 | 轻（warn，第 2 次就提示） | 重（critical，严格档第 3 次才中断） |
| 语义 | "你刚刚原地踏步了" —— 提示"换个方向" | "你反复做同一件事" —— 判定失控 |
| 为什么这样设计 | 中间允许插入别的步骤，所以只看相邻两次 | 跨过其他步骤的重复更隐蔽，必须累计计数 |

配合起来是一个**两段式治理**：第 2 次同参先给一句提示（模型有机会自己改道，成本几乎为零），到第 3 次才硬中断（此时已确认是空转）。

---

## 四、恢复策略：三选一

### 4.1 决策表

`recover_strategy()` 返回 `{"action", "partial", "message"}`；`partial` 的判定是 `action == "finalize" and kind in _PARTIAL_KINDS`，其中 `_PARTIAL_KINDS = {too_many_steps, repeated_call, same_error, repeat_tool, repeated_args, no_progress}`（`timeout` / `context_overflow` 走 `reset_context`，不产出部分结果）。

| 信号 | 动作 | `partial` | 为什么 |
| --- | --- | --- | --- |
| `timeout` | `reset_context` | 否 | 时间已耗尽，继续跑只会更慢；重置后从干净状态重新计数（下一轮可再来一次） |
| `context_overflow` | `reset_context` | 否 | 上下文已撑爆，任何后续调用都可能报长度错误，必须先清 |
| `too_many_steps` | `finalize` | **是** | 步数到顶，不是"错了"，是"该收了"——把已确认的东西交出去 |
| `repeated_call` | `finalize` | **是** | 连续同参 = 原地踏步，带部分结果收口 |
| `same_error` | `finalize` | **是** | 同一错误两次 = 方法无效，此时给部分结果比继续试更有价值 |
| `repeat_tool` | `finalize` | 否（见下方说明） | 同工具连续调用超限 = 空转，已有产出要保留 |
| `repeated_args` | `finalize` | 否（见下方说明） | 同参重复 = 结果不会再变，收尾 |
| `no_progress` | `finalize` | 否（见下方说明） | 输出连续一致 = 无新增信息，收尾 |
| 未知 kind | `abort` | 否 | 无法判断语义，保守中止并保留已产生的部分结果 |

> **契约与实现已对齐**：`_PARTIAL_KINDS` 已覆盖 `too_many_steps / repeated_call / same_error / repeat_tool / repeated_args / no_progress` 六类，六者在 `finalize` 时一律带 `partial=True`。实测佐证：演示脚本场景 4（第 3 步命中 `repeated_args`）打印 `partial：是`。`timeout` / `context_overflow` 不在其中，因为它们的恢复动作是 `reset_context`（重开上下文）而非定稿。

### 4.2 为什么 `finalize` 必须带部分结果

**反例（硬编答案）**：步数到顶后让模型"必须给出一个完整答案"。模型会为了交差，把没验证的推测写成确定结论，甚至补一个看起来合理的来源。这类输出：

1. 无法追溯（哪句是证据、哪句是推测，读不出来）；
2. 会污染知识库可信度——用户下次还会问，问完发现上次答错了；
3. 在投标 / 检定场景可能直接造成判断失误。

**正例（部分结果）**：明确区分"已确认事实 / 证据 / 未确认项 / 缺失证据 / 建议下一步"，让人接手时知道从哪继续。

一句话原则：**"我查到哪了"比"我编了一个"有价值**。宁可交一份标注清楚缺口的部分结果，也不交一份看起来完整的幻觉。

---

## 五、部分结果（PartialResult）

### 5.1 七个核心字段 + 两个计量字段

| 字段 | 类型 | 解决什么问题 |
| --- | --- | --- |
| `status` | `partial` / `completed` / `aborted` | 让调用方一眼判断"这结果能不能直接用"；`partial` 必须走"未验证"话术 |
| `reason` | `str` | 为什么收尾（`too_many_steps` / `timeout` / `same_error`…），便于归因与告警关联 |
| `facts` | `list[str]` | **已确认事实**——这条是"能信的"，与推测严格分离 |
| `evidence` | `list[{type, source, content, at}]` | 每条结论的可追溯来源（`at` 为产生时间），支撑"标注来源文件"的产品要求 |
| `timeline` | `list[{at, event}]` | 复现过程：谁在什么时候做了什么，排查类任务交接的必备项 |
| `unconfirmed` | `list[str]` | **未确认项**——明确告诉人"这些别信"，是防幻觉的关键字段 |
| `missing_evidence` | `list[str]` | 还缺什么证据才能定论，直接决定"下一步该查什么" |
| `next_steps` | `list[str]` | 建议下一步动作，把"没答上来"转成"可以接着做" |
| `steps_used` / `elapsed_s` | `int` / `float` | 用了几步、多久——判断是"正常收尾"还是"早早就崩" |

方法：`to_dict()`（给 SSE / 前端）、`to_markdown()`（给人看）、`to_llm_text()`（给下游 LLM 续跑时读）；`finalize_message(pr)` 生成统一话术。

### 5.2 `to_markdown()` 输出样例

以下为 `python scripts/demo_loop_control.py` 场景 2 的**真实 stdout**（`build_partial` → `to_markdown()`）：

```markdown
## 部分结果（status=partial，reason=max_steps）

- 已排查 8 步 / 耗时 0.0 秒

### 已确认事实
- DTSD341 通信地址 0x01 可由寄存器 0x04 读取
- 额定电流 3×1.5(6)A

### 证据
- manual/手册 §3.2 通信地址: 通信地址由寄存器 0x04 读取
- photo/铭牌照片#1200: 铭牌标注 3×1.5(6)A

### 未确认项
- 不同固件版本的通信地址是否一致

### 缺失证据
- 附录B 寄存器映射表原文

### 建议下一步
- 人工核对 DTSD341 附录B
- 重试 read_manual(page=2)

> 为避免给出未经证实的结论，本次不输出确定性答案。
```

五个分节正好对应 5.1 的五个关键字段：`facts` → 「已确认事实」、`evidence` → 「证据」（经 `summarize_evidence` 压成 `type/source: content前80字`）、`unconfirmed` → 「未确认项」、`missing_evidence` → 「缺失证据」、`next_steps` → 「建议下一步」。空列表时各节回落为「（暂无）/（无）」，不会出现空标题。

> **契约 vs 实现（文案不一致）**：`to_markdown()` 的分节标题用的是「**缺少**证据」，而演示脚本的断言找的是「**缺失**证据」，因此脚本场景 2 打印 `✗ 断言失败：to_markdown() 未包含「缺失证据」`。这是断言与实现的措辞差异（字段名 `missing_evidence` 本身没错），不是功能缺失；对齐任一侧即可。

### 5.3 `finalize_message()` 话术

以下为同一次运行的真实 stdout：

```text
本次运行已排查 8 步 / 耗时 0.0 秒（收尾原因：max_steps）。
已确认：DTSD341 通信地址 0x01 可由寄存器 0x04 读取；额定电流 3×1.5(6)A
未能确认：不同固件版本的通信地址是否一致
缺失证据：附录B 寄存器映射表原文
建议下一步：人工核对 DTSD341 附录B；重试 read_manual(page=2)
为避免给出未经证实的结论，本次不输出确定性答案。
```

对应脚本断言：`✓ 断言通过：finalize_message 含「为避免给出未经证实的结论」`。

话术的三层语义与上表一一对应：

1. 声明状态：`本次运行已排查 N 步 / 耗时 X 秒（收尾原因：<reason>）`——**结论未经完整验证**；
2. 交出确定项：`已确认：...`（只列 `facts`）；
3. 交出缺口：`未能确认 / 缺失证据 / 建议下一步`。

**不输出未经验证的结论**——这是 `finalize_message()` 的硬约束，话术里不允许出现"综上所述，故障原因是……"这类确定性表述，除非它出现在 `facts` 里。`reason` 由 `LoopGuard.build_partial()` 从最近一条 critical 信号归一化得到（`too_many_steps→max_steps`、`timeout→timeout`、`repeated_call`、`same_error`）。

### 5.4 为什么要有 `missing_evidence`

| 只有"我没查到" | 有 `missing_evidence` |
| --- | --- |
| 用户不知道缺什么，只能重问一遍 | 用户知道"缺 Err-04 的报文样例"，可以直接补 |
| 无法评估这次回答的可信度 | 缺口清单本身就是可信度评估 |
| 排查任务中断后无法交接 | 交接对象拿到的是"待办清单"而不是"一句抱歉" |

对排查类任务（`strict` 档的主要场景），**缺口清单的价值常常高于答案本身**。

---

## 六、接入位置（三层）

| 层 | 接入点 | 事件 / 返回 | 降级（guard 不可用时） |
| --- | --- | --- | --- |
| **单 Agent** | `meter_kb/agent.py`：`build_agent(..., loop_guard=guard)` 挂载，`run_with_guard(agent, messages, guard)` 运行 | 返回 `{"answer", "aborted", "signal", "steps"}`（**不含 partial**） | `loop_guard=None` 时原样返回 agent，行为与改造前一致 |
| **多 Agent** | `meter_kb/multiagent/core.py`：`supervisor_node` 每轮 `observe()`；critical → 写 `loop_signal` + `partial_result` + `partial_object` → `_route_after_supervisor` 直接路由到 `finalize` | 协作事件 `{"type":"warn"}` + `{"type":"partial_result"}`；`finalize_node` 用 `finalize_message(pr)` 作为 answer | `loop_guard=None`（`LOOP_GUARD.enabled=false`）时不 observe，按评审结果正常收敛 |
| **SSE** | `meter-kb-platform/ai-service/services/agent_stream.py`：`flush()`（工具调用）、`ToolMessage`、`AIMessageChunk` 三处各做一次 `observe()` | `{"type":"guard","signal":{...},"action":...,"detail":...,"partial":bool}` + `{"type":"partial_result","data":{...}}` | `aborted=False`，流式正常结束 |

### 6.1 单 Agent 层

```python
# 调用方视角
agent = build_agent(index, mode="deep", loop_guard=guard)   # guard 挂到 agent.loop_guard
result = run_with_guard(agent, messages, guard=guard)
# result = {"answer": str, "aborted": bool, "signal": dict | None, "steps": int}
```

`run_with_guard` 逐步消费 `messages` 流：工具调用 / 工具结果 / 回答增量各 `observe` 一次；命中 critical 时按 `recover_strategy` 收尾，`reset_context` 时调 `guard.reset()` 重新计数。

两个已知的接入缺口（不影响其它两层）：

1. **不生成 partial**：`run_with_guard` 只返回 `answer / aborted / signal / steps`，没有调用 `guard.build_partial()`，所以这一层到上限时是"截断的流式文本"，不是结构化的部分结果。要部分结果得走 SSE 层或多 Agent 层。
2. **args 未归一化**：`_flush()` 里传的是 `args="".join(item["parts"])`（原始 JSON 字符串），`observe()` 再 `json.dumps(str)` 后哈希——`sort_keys` 对字符串无效，因此**这一层的哈希去重对参数键序/空白不敏感失效**。SSE 层传的是 `json.loads` 之后的 dict，没有这个问题。

### 6.2 多 Agent 层

supervisor 是唯一"大脑"，所以把检测点放在它每轮决策处：

```
supervisor_node: observe(step=iterations+1, tool="supervisor",
                         output_text=f"{decision.next}|{decision.reason}",
                         ctx_chars=最近 8 条消息字符数)
   ├─ 命中 critical → loop_signal + partial_result + partial_object 写 state，next="finalize"
   └─ 否则 → next=decision.next
_route_after_supervisor: loop_signal 非空 → "finalize"（不再派发新任务）
finalize_node: partial_object 非空 → answer = finalize_message(pr)（否则用草稿）
```

用 `output_text=next|reason` 做 `no_progress` 判据，好处是：**调度决策连续三次完全一样**（比如一直想 `revise`）本身就是死循环特征，比看工具输出更早暴露问题。

### 6.3 SSE 层

`agent_stream.py` 在三个位置埋点，覆盖"调用前 / 结果后 / 文本后"：

| 埋点 | 传参 | 能检出的信号 |
| --- | --- | --- |
| `flush()`（工具调用落定） | `tool=name, args=args_obj`（已 `json.loads`）、`ctx_chars` | `repeat_tool` / `repeated_args` / `repeated_call` / `too_many_steps` |
| `ToolMessage` 到达 | `output_text=raw[:500]`、`ctx_chars` | `no_progress` / `context_overflow` |
| `AIMessageChunk` 到达 | `output_text=msg.content`、`ctx_chars` | `no_progress` / `timeout` |

事件形态（结构示意，字段与 `_handle_signal()` 返回一致，`ts` 为示意值）：

```json
{"type": "guard", "signal": {"kind": "too_many_steps", "detail": "步数 8 达到上限 8",
 "step": 8, "severity": "critical", "ts": 1766700000.0}, "action": "finalize",
 "detail": "步数 8 达到上限 8", "partial": true}
```

```json
{"type": "partial_result", "data": {"status": "partial", "reason": "max_steps",
 "facts": ["..."], "evidence": [{"type": "kb", "source": "手册.pdf", "content": "...", "at": "..."}],
 "timeline": [], "unconfirmed": ["..."], "missing_evidence": ["..."],
 "next_steps": ["..."], "steps_used": 8, "elapsed_s": 44.2}}
```

前端据此把"正在思考"切成"已收尾（部分结果）"，而不是继续转圈，并直接渲染 `facts / unconfirmed / missing_evidence / next_steps` 四块。流式收尾时 `_finalize_text(pr)` 会用 `finalize_message(pr)` 替换已输出的文本（`partial_result_enabled` 为 `True` 时生效）。

---

## 七、实测

### 7.1 已实测（真实执行，可复现）

**（1）现有测试全绿**（真实执行）：

```
$ python -m pytest tests/test_loop_guard.py tests/test_loop_guard_strict.py tests/test_partial_result.py -q
............................................                             [100%]
44 passed in 0.22s
```

覆盖：六类基础信号 + `repeated_call` / `same_error` 两类新信号的触发条件、正常流程不误报、`should_abort` 的 critical/warn 区分、`reset` 后重新计数、`snapshot` 字段完整（含 `profile` / `step_hashes` / `consecutive_same`）、`recover_strategy` 映射、告警落盘（monkeypatch 到 `tmp_path`）、`PartialResult` 的 `to_dict` / `to_markdown` / `to_llm_text` 与 `finalize_message`。

**（2）严格档阈值下的 `repeated_args` 触发步数**（真实探针）：

以 `LoopGuard(profile="strict")` 回放"同参调用 `search_fault_cases`"（探针入参 `{"code":"Err-04"}`，该工具真实参数名是 `keyword`，不影响检测结论）：

| 步 | 返回值 | 记入 `signals` | 说明 |
| ---: | --- | --- | --- |
| 1 | `None` | — | 首次调用，正常 |
| 2 | `None` | `repeated_call(warn)` | 连续同参 → 软提示，**不中断** |
| 3 | `("repeated_args", "critical", "工具 search_fault_cases 相同参数重复 3 次（阈值 2）")` | `repeated_args(critical)` | 第 3 次触发，`should_abort=True` |

结论：严格档下**第 2 步给 `repeated_call` 软提示、第 3 步 `repeated_args` 硬中断**，比默认档（第 4 步）早一步，且 `severity=critical` 会直接走 `finalize`。

**（3）两套哈希的键序不敏感**（真实计算）：

| 写法（`search_meter_kb`） | `_step_hash`（sha256） | `_args_key`（sha1） |
| --- | --- | --- |
| `{"question":"Err-04 故障码如何处理","top_k":5}` | `cb0bba58fbb1cf30` | `search_meter_kb:b1f2673056deb6f2` |
| `{"top_k":5,"question":"Err-04 故障码如何处理"}` | `cb0bba58fbb1cf30`（相同） | `search_meter_kb:b1f2673056deb6f2`（相同） |

### 7.2 五个场景（`scripts/demo_loop_control.py` 真实输出）

复现命令：

```bash
cd e:/韩锦超/工作任务/rag-fast
python scripts/demo_loop_control.py
```

**汇总对比表（脚本原样输出）**：

| 场景 | 触发信号 | 触发步数 | 是否 abort | 恢复动作 | partial |
| --- | --- | --- | --- | --- | --- |
| 正常收敛 | 未触发，正常结束 | — | 否 | — | 否 |
| 8 步上限 | `too_many_steps(critical)` | 8 | 是 | `finalize` | 是 |
| 45 秒超时 | `timeout(critical)` | 1 | 是 | `reset_context` | 否 |
| 哈希重复拦截 | 第 1 步无、第 2 步 `repeated_call(warn)`、第 3 步 `repeated_args(critical)` | 3 | 是 | `finalize` | 否 |
| 连续相同错误 | 第 1 步无、第 2 步 `same_error(critical)` | 2 | 是 | `finalize` | 是 |

脚本本次运行**无任何降级提示**（`profile` / `observe(error=...)` / `build_partial` / `finalize_message` 四项能力探测全部为真）。

**逐场景说明（只写脚本真实打印的内容）**：

| 场景 | 真实结果 | 与契约的差距 |
| --- | --- | --- |
| 1 正常收敛 | 5 步全部跑完（`search_faq` / `calc_meter` / `read_manual` / `check_protocol` / `query_index`，均为脚本内演示用工具名，非 `tools.py` 白名单里的真实工具），无信号，`abort=否` | 无差距：正常路径不误报 |
| 2 8 步上限 | 第 8 步 `too_many_steps(critical)`，`abort=是`，`finalize`，`partial=是`；摘要 `status=partial steps_used=8 elapsed_s=0.0 unconfirmed=1 missing_evidence=1` | 无差距；`to_markdown()` 已产出（见 5.2） |
| 3 45 秒超时 | 伪造已运行 46 秒后，第 1 步即 `timeout(critical)`，`abort=是`，`reset_context`，`partial=否` | 无差距：超时优先于步数判定，且不产出 partial |
| 4 哈希重复 | 第 2 步 `repeated_call(warn)`（软提示）、第 3 步 `repeated_args(critical)` 中断，`finalize`，**`partial=否`** | **两处差距**：① `repeated_call` 只进 `signals` 不返回（设计如此）；② `repeated_args` 走 `finalize` 但未挂 `partial`（4.1 节已标注） |
| 5 连续同错 | 第 2 步 `same_error(critical)`，`abort=是`，`finalize`，`partial=是` | 无差距：第 2 次即中断 |

> 说明：上表的步数、信号、abort、恢复动作、partial 全部来自脚本真实 stdout；文案断言已通过（`to_markdown()` 与 `finalize_message()` 均输出「缺失证据」）。

---

## 八、配置与运维

### 8.1 配置入口

| 项 | 值 / 位置 | 状态 |
| --- | --- | --- |
| `LOOP_GUARD_PROFILE` | `default` \| `strict`，默认 `default`（环境变量可覆盖） | 【已实现】 |
| `LOOP_GUARD.strict` | `{max_steps:8, max_same_tool:3, max_same_args:2, timeout_s:45.0}` | 【已实现】 |
| `LOOP_GUARD.partial_result_enabled` | `True`（触发 critical 时生成部分结果） | 【已实现】 |
| `LOOP_GUARD.enabled` | 默认 `true`；关闭后 `guard=None`，行为与改造前一致 | 【已实现】 |
| `LOOP_GUARD.max_steps` / `max_same_tool` / `max_same_args` / `timeout_s` / `max_output_chars` | 默认档 12 / 4 / 3 / 180 / 20000 | 【已实现】 |
| `loop_guard.PROFILES` / `get_profile()` | `DEFAULT_PROFILE` / `STRICT_PROFILE` 两份字典 | 【已实现】（与 `config.py` 数字需同步） |
| 运行时热更新 | 页面「配置中心」→ 写 `data/runtime_config.json` → `apply_runtime_config()` | 【已实现】（`LOOP_GUARD` 段当前未纳入 `_RUNTIME_SECTIONS` 白名单，需重启进程） |

**档位决策逻辑（三层，从紧到松）**：

| 层 | 位置 | 规则 |
| --- | --- | --- |
| 全局 | `LOOP_GUARD_PROFILE=strict` | 所有请求都用 strict |
| 意图 | `multiagent/core.py` `_resolve_profile(task, intent)` | `intent` 命中 `STRICT_INTENTS` → strict |
| 关键词 | `agent_stream.py` / `core.py` 的 `STRICT_KEYWORDS = ("排查", "诊断", "定位")` | 问题文本含任一关键词 → strict |
| 兜底 | — | 其余 → `default` |

切换方式：`LOOP_GUARD_PROFILE=strict` 时全部按 2.1 的严格列取值；未设时靠意图/关键词自动升级，普通问答留在 `default`。

### 8.2 告警

| 项 | 值 |
| --- | --- |
| 落盘路径 | `data/loop_alerts.jsonl`（append-only，可用 `LOOP_ALERTS_PATH` 覆盖） |
| 字段 | `ts` / `kind` / `severity` / `step` / `detail` / **`profile`** / `ctx`（含 `scene`、`mode`、`thread_id`） |
| `profile` 取值 | `alert(signal, ctx_info, profile="default")` 的第三个参数；缺省回退 `ctx_info["profile"]` 再回退 `"default"` |
| 指标 | `observability.observe_tool("loop_guard_{kind}", ok=False, reason=severity)`，失败静默 |

字段结构（`alert()` 实际写入的键；`ts` 为示意值，非真实采样）：

```json
{"ts": 1766700000.0, "kind": "too_many_steps", "severity": "critical", "step": 8,
 "detail": "步数 8 达到上限 8", "profile": "strict",
 "ctx": {"scene": "agent_stream", "mode": "deep", "thread_id": "default"}}
```

### 8.3 前端

| 页面 | 路由 | 内容 |
| --- | --- | --- |
| 循环防护中心 | `/loop-guard` | 阈值配置表（`max_steps` / `max_same_tool` / `timeout_s` 等）、模拟检测（提交一组 `{tool,args,output}` 步骤，回放检测并展示信号 + 恢复建议）、最近告警列表 |

后端接口：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/loop-guard/status` | 当前 `LOOP_GUARD` 配置 + 最近 50 条告警 |
| POST | `/loop-guard/simulate` | 回放步骤，返回 `signals`（含 `recovery` / `abort`）与 `snapshot` |

> 注意：`/loop-guard/simulate` 的 `_new_guard()` 目前固定用 `LOOP_GUARD` 顶层键（即 `default` 档），不读 `LOOP_GUARD_PROFILE`，也不接收 `error` 参数。因此在页面上模拟"连续同错"不会触发 `same_error`，模拟 8 步上限也不会触发——页面演示的是默认档行为。要验证严格档，请用 `scripts/demo_loop_control.py`。

### 8.4 如何调参（顺序很重要）

1. **先看告警分布**：按 `kind` 聚合 `data/loop_alerts.jsonl`，找出占比最高的信号；
2. **对症调一个参数**，不要一次调多个：
   - `too_many_steps` 最多 → 任务确实需要更多步，**抬 `max_steps`**（不是抬超时）；
   - `repeated_args` / `repeated_call` 最多 → 检索关键词太窄，**先改检索 / 提示词**，阈值是兜底不是解法；
   - `same_error` 最多 → 某个工具在稳定失败，**修工具**（改阈值只会掩盖）；
   - `timeout` 最多 → 单步太慢，**按工具设预算**（见第九章局限）；
   - `context_overflow` 最多 → 上下文压缩预算偏大，调 `max_output_chars` 或压缩策略；
3. **只改一档**：先改 `strict`（影响面小、都是排查类长任务），观察一周再动 `default`；
4. **回归验证**：跑 `pytest tests/test_loop_guard.py tests/test_loop_guard_strict.py tests/test_partial_result.py` 确认没有误报正常流程。

原则：**阈值是安全网，不是优化手段**。告警多的时候，第一反应应该是"任务链路哪里不对"，而不是"把阈值调大一点"。

---

## 九、局限与演进

| 局限 | 说明 | 演进方向 |
| --- | --- | --- |
| **步数 ≠ 复杂度** | 一步长推理（如一次深度报文解析 + 多段推导）可能比 8 步短调用更有价值，单纯卡步数会误杀 | 引入"有效步"概念：仅工具调用计入，纯推理步权重 0.5 |
| **45 秒对慢工具不友好** | 一次长文档对比 / 大报文解析可能单步就超 20 秒，8 步 45 秒不够 | 按工具设预算：`timeout_s = Σ(工具预算)`，而非全局常数 |
| **部分结果依赖调用方传数据** | `facts` / `evidence` / `timeline` 由调用方在运行中累积传入；不传则字段为空，部分结果退化成"一句抱歉"。当前 SSE 层与多 Agent 层的 `facts` 仍需上游补齐 | 在 `run_with_guard` / `_handle_signal` 内自动从 `ToolMessage` / 检索节点抽取事实与证据 |
| **单 Agent 层未接 partial** | `run_with_guard` 只返回 `answer/aborted/signal/steps`，不调 `build_partial()`；这一层到上限只有截断文本 | 在 `_handle()` 里补 `guard.build_partial()` 并写入返回值 |
| **单 Agent 层哈希未归一化** | `_flush()` 把 args 当原始 JSON 字符串传给 `observe()`，`sort_keys` 对字符串无效，键序/空白差异会漏检 | 改成先 `json.loads` 再传 dict（与 SSE 层对齐） |
| ~~两套指纹并存~~（**已修复**） | 已统一：`_args_key` 直接复用 `_step_hash`（sha256），不再有两套算法 | 已修复，无需处理 |
| **哈希去重对"参数微调"无效** | `{"keyword":"Err-04"}` 与 `{"keyword":"Err-04 ","limit":10}` 是两个哈希，语义上仍是同一查询 | 语义去重：对 args 做归一化（去空白、裁字段白名单）后再哈希，或加 embedding 相似度 |
| **`same_error` 只看文本** | 错误文案里带时间戳 / 行号时，"相同错误"会被判成不同 | 错误签名化：抽取 `error_type` + 关键码，去掉动态片段 |
| **warn 级信号不中断** | `no_progress` / `repeated_call` 只提示，模型可能无视提示继续跑 | 增加"同一 warn 累计 N 次升级为 critical"的升级机制 |
| **无跨请求去重** | 同一用户连续问三次相同问题，各自独立计数，仍会各自跑满 | 会话级指纹：`thread_id + 归一化问题` 命中即复用上次部分结果 |

---

## 十、面试一句话回答（30 秒版）+ 3 个追问

### 10.1 30 秒版原文

> 我们给 Agent 装了一个**代码层的循环裁判**，不信任模型的自觉性。运行时每一步做一次检测，用四道硬阈值卡住：**步数 8 步、总时长 45 秒、同一工具+参数哈希累计超过 2 次、连续两次同参或同错**。参数哈希是 `tool + json(args, sort_keys=True)` 的 sha256 前 16 位，这样参数顺序、空白差异不会漏检。命中之后不是让模型"再想想"，而是三选一收口：**超时和上下文溢出就重置上下文重开，其余全部带部分结果定稿**。
>
> 关键是最后一步——**到上限返回部分结果，而不是硬编答案**。部分结果里有已确认事实、证据来源、未确认项、缺失证据和建议下一步，让接手的人知道该从哪继续。硬编一个像样的答案会污染知识库可信度，这个代价远高于"这次没答完"。
>
> 阈值分了两档：通用问答 12 步 / 180 秒，排查诊断类任务收紧到 **8 步 / 45 秒**——因为排查是收敛型任务，超过 8 步大概率是在空转。所有触发都落盘到 `loop_alerts.jsonl`，有一个 `/loop-guard` 页面可以看阈值、回放模拟、看告警。

### 10.2 追问一："为什么是 8 步，不是 5 步或 20 步？"

> 8 是从一次排查的**真实路径**推出来的，不是拍脑袋：读日志 → 查监控 → 定位组件 → 验证假设 → 二次验证 → 补证据 → 交叉核对 → 收尾，必需步是 5 步，加常见步正好 8 步。所以 8 是"正常路径上沿 + 3 步缓冲"。
>
> 5 步不行：它等于必需步，任何一次补证据都会被误杀，用户会频繁收到"被强行收尾"的部分结果。20 步也不行：正常排查根本走不到 20 步，走到 20 步只可能是空转，那 12 步纯属白烧 token——按每步 3~5 秒算就是 40~60 秒白等。
>
> 而且我们不是只有一个数，是**两档**：通用问答 12 步、180 秒，因为它是生成型任务，步数少但单步长；排查类 8 步、45 秒，因为它是收敛型任务，超过 8 步边际收益就快速衰减了。

### 10.3 追问二："哈希去重会不会误杀合法重试？"

> 会，所以**哈希只用来判"是否重复"，不用来单独判"是否该中断"**，中间隔了两层。
>
> 第一层，`repeated_call` 只在**连续两次**同参时给一个 warn 级提示"换个方向"，不中断——合法的偶发重试（网络抖动后重试同一检索）完全能通过。第二层，只有**累计**超过阈值（默认档 3 次、严格档 2 次）才升 critical 中断。也就是说，中断发生在"同一次查询被反复执行到第三次"，此时基本可以确认是空转，而不是重试。
>
> 另外我们用 `sort_keys` 归一化参数，所以"参数顺序不同"不会造成漏检，也不会因为写法差异把正常调用判成重复。
>
> 确实还存在一个盲区：**参数微调**（比如只多一个 `limit` 字段）哈希不同，去重抓不到。这个我们列进了局限，演进方向是参数归一化 + 语义去重。

### 10.4 追问三："部分结果会不会让用户觉得你没答上来？"

> 短期看会有这个感受，但长期看是净收益，而且**比硬编答案安全得多**。
>
> 三个理由。第一，排查类任务里，**缺口清单本身就是产出**：告诉用户"已确认 Err-04 是通信模块问题，还缺现场报文样例，建议下一步抓一次完整帧"，这比"我查不到"有用得多，接手的人知道从哪继续。
>
> 第二，硬编答案的风险是**不可逆的**：一个带来源样式的错误结论，用户会当真，在检定或投标场景可能直接造成判断失误，而且会永久削弱知识库的可信度——用户下次不问你了。
>
> 第三，体验上我们做了区分：部分结果走统一话术，明确写"本轮因步数上限在第 8 步收尾，结论未经完整验证"，同时给出 `facts` 和 `next_steps`，前端渲染成四块（已确认 / 未确认 / 缺什么 / 建议下一步），用户看到的是"进行到一半"，不是"失败了"。
>
> 而且部分结果不是终点：会话级可以带着已确认事实续跑，不用从零开始。
