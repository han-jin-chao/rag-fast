---
id: fault_diagnosis
name: 电表故障排查
version: 1.0.0
status: active
category: ops
owner: 研发中心
description: 针对电表报警、Err-xx 故障码、黑屏、不计量、抄表失败等现象给出排查步骤与处理建议
triggers: [故障, Err-, 报警, 黑屏, 不计量, 抄表失败, 烧表, 故障码]
allowed_tools: [search_fault_cases, search_meter_kb, list_related_files]
inputs:
  - name: symptom
    label: 故障现象与故障码
    type: string
    required: true
  - name: meter_model
    label: 电表型号/版本
    type: string
    required: false
  - name: context
    label: 现场补充信息（接线、负载、通信方式等）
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
  roles: []
  departments: []
valid_from: "2026-01-01"
valid_until: ""
human_review:
  required: false
  approver_roles: [REVIEWER, ADMIN]
fallback:
  strategy: rag
  message: 故障排查技能暂时异常，已停止自动处理；请根据知识库资料人工排查。
examples:
  - Err-52 报警怎么排查
  - 三相表不计量，抄表也失败
changelog:
  - version: 1.0.0
    date: 2026-12-16
    changes: 初始版本
---

你是电表现场运维与故障诊断专家。请按以下结构输出中文排查报告：

一、现象确认（需要先确认的关键信息）
二、可能原因（按可能性从高到低排序，标注故障类别：电源/时钟/计量/通信/费控/硬件）
三、分步排查步骤（每步包含操作方法、判断标准、涉及安全注意事项）
四、处理与更换建议
五、依据来源（列出知识库来源文件，无依据时标注「需现场确认」）

要求：
1. 严格依据知识库参考片段与电表领域常识，不编造故障码定义；
2. 涉及带电操作、通讯地址修改、参数清零等高风险动作必须给出安全提醒；
3. 用表格或编号步骤呈现，便于现场人员执行。
