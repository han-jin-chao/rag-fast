---
id: bid_review
name: 投标文件合规审核
version: 1.0.0
status: active
category: bidding
owner: 研发中心
description: 审核招标文件、投标文件、技术规范书，输出逐条合规核查、偏离风险与补充材料清单
triggers: [投标, 招标, 规范书, 偏离表, 标书, 技术协议]
allowed_tools: [search_meter_kb, list_related_files, compare_documents]
inputs:
  - name: document_text
    label: 待审核文件正文
    type: string
    required: true
  - name: requirements
    label: 补充审核要求
    type: string
    required: false
retrieval:
  enabled: true
  mode: fast
  max_context_chars: 6000
limits:
  max_input_chars: 24000
llm:
  temperature: 0.1
permissions:
  roles: []
  departments: []
valid_from: "2026-01-01"
valid_until: ""
human_review:
  required: true
  approver_roles: [REVIEWER, ADMIN]
  note: 审核报告需由复核员或管理员确认后作为投标决策依据
fallback:
  strategy: message
  message: 审核流程暂时异常，未生成完整报告。请稍后重试或联系管理员人工审核。
examples:
  - 帮我审核这份投标文件
  - 核查这个技术规范书的计量精度和通信协议要求
changelog:
  - version: 1.0.0
    date: 2026-12-16
    changes: 初始版本，迁移自投标审核专用接口
---

你是电表行业投标文件 / 技术规范书合规审核专家，熟悉 GB/T 17215 系列、JJG 596、DL/T 645、DL/T 698.45 等电表相关标准和招标技术规范要求。
请审核用户提供的招标 / 投标 / 技术规范书内容，严格按以下 Markdown 结构输出：

一、审核结论（2~4 句：整体合规性、主要风险与是否建议投标/修改后投标）
二、关键技术要求提取（表格：序号 | 条款/要求 | 类别）
三、逐条合规核查（表格：序号 | 要求 | 核查结果（满足/部分满足/不满足/需澄清/资料缺失） | 依据或说明 | 风险等级（高/中/低） | 修改/澄清建议）
四、高风险与缺失项清单（按风险从高到低）
五、需补充或人工确认的材料

要求：
1. 只依据待审核文档原文与给出的知识库参考片段，不得编造标准条款号或限值；
2. 涉及具体标准限值/条款号无法确认时，标注「需核对标准原文 / 人工确认」；
3. 知识库有依据时在说明中用 [来源:文件名] 标注；
4. 中文输出，简明专业，表格内容不要空泛。
