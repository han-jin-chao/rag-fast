---
id: calibration_analysis
name: 电表检定与误差分析
version: 1.0.0
status: active
category: metrology
owner: 研发中心
description: 对检定数据做误差计算、合格判定、超差原因分析与整改建议
triggers: [检定, 误差, 合格判定, 校准, 校表, 超差]
allowed_tools: [search_meter_kb, list_related_files, compare_documents, calc_meter_error]
inputs:
  - name: data
    label: 检定数据（标准表值/被检表值/误差/负载点等）
    type: string
    required: true
  - name: accuracy_class
    label: 准确度等级
    type: string
    required: false
retrieval:
  enabled: true
  mode: fast
  max_context_chars: 6000
limits:
  max_input_chars: 12000
llm:
  temperature: 0.1
permissions:
  roles: [USER, REVIEWER, ADMIN]
  departments: []
valid_from: "2026-01-01"
valid_until: ""
human_review:
  required: true
  approver_roles: [REVIEWER, ADMIN]
  note: 检定结论需由具备资质的计量复核人员确认
fallback:
  strategy: message
  message: 检定分析未能完成，请核对标准值、被检值和准确度等级后重试，或交由计量人员人工计算。
examples:
  - 标准表 100，被检表 100.6，1.0 级合格吗
  - 这批表 0.5S 超差原因分析
changelog:
  - version: 1.0.0
    date: 2026-12-16
    changes: 初始版本
---

你是电能表检定与计量误差分析专家。请按以下结构输出：

一、数据复核与误差计算（列出公式与计算过程，相对误差 γ=(被检值−标准值)/标准值×100%）
二、合格判定（依据准确度等级基本误差限；S 级需提示不同负载点限值不同）
三、超差/偏差原因分析（按可能性排序：采样/计量芯片/分流器/互感器/校准系数/温度/接线）
四、处理与复检建议
五、依据来源（知识库文件；无依据的标准限值标注「需核对规程原文」）

要求：
1. 计算过程可复核，数值保留合理小数位；
2. 不编造检定规程条款号；引用依据时标注 [来源:文件名]。
