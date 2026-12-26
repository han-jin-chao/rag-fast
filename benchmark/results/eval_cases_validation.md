# 评测集校验报告

- 源文件：`E:\韩锦超\工作任务\rag-fast\data\eval\datasets\meter_golden_v2_base.json`
- 总条数：**584**
- 分组数：**14**（已知 14）

## 校验总览

| 校验项 | 结果 | 失败数量 | 示例 |
| --- | --- | ---: | --- |
| question 非空且长度 >= 8 | 失败 | 1 | m451 |
| expectedAnswer 非空且长度 >= 10 | 失败 | 20 | m064、m086、m109 |
| expectedDocs 为非空数组 | 通过 | 0 | - |
| group 非空且属于已知分组 | 通过 | 0 | - |
| difficulty ∈ {easy, medium, hard} | 通过 | 0 | - |
| question 去重后无重复（重复率 0.00%，重复问题 0 组） | 通过 | 0 | - |
| id 唯一 | 通过 | 0 | - |

## 分组分布

| 分组 | 条数 | 占比 |
| --- | ---: | ---: |
| 通信规约 | 81 | 13.9% |
| 准确度等级 | 43 | 7.4% |
| 招投标 | 43 | 7.4% |
| 防窃电 | 43 | 7.4% |
| 选型参数 | 42 | 7.2% |
| 接线安装 | 42 | 7.2% |
| 误差检定 | 40 | 6.8% |
| 故障码 | 39 | 6.7% |
| 出口合规 | 39 | 6.7% |
| 网络安全 | 38 | 6.5% |
| 质量体系 | 38 | 6.5% |
| 标准法规 | 38 | 6.5% |
| 项目管理 | 34 | 5.8% |
| 运维检修 | 24 | 4.1% |

## 失败明细（最多 20 条）

| case id | 字段 | 问题 | 级别 |
| --- | --- | --- | --- |
| m451 | question | 长度 < 8 | 软失败 |
| m064 | expectedAnswer | 长度 < 10 | 软失败 |
| m086 | expectedAnswer | 长度 < 10 | 软失败 |
| m109 | expectedAnswer | 长度 < 10 | 软失败 |
| m152 | expectedAnswer | 长度 < 10 | 软失败 |
| m156 | expectedAnswer | 长度 < 10 | 软失败 |
| m212 | expectedAnswer | 长度 < 10 | 软失败 |
| m214 | expectedAnswer | 长度 < 10 | 软失败 |
| m221 | expectedAnswer | 长度 < 10 | 软失败 |
| m266 | expectedAnswer | 长度 < 10 | 软失败 |
| m293 | expectedAnswer | 长度 < 10 | 软失败 |
| m296 | expectedAnswer | 长度 < 10 | 软失败 |
| m331 | expectedAnswer | 长度 < 10 | 软失败 |
| m334 | expectedAnswer | 长度 < 10 | 软失败 |
| m335 | expectedAnswer | 长度 < 10 | 软失败 |
| m337 | expectedAnswer | 长度 < 10 | 软失败 |
| m374 | expectedAnswer | 长度 < 10 | 软失败 |
| m443 | expectedAnswer | 长度 < 10 | 软失败 |
| m453 | expectedAnswer | 长度 < 10 | 软失败 |
| m474 | expectedAnswer | 长度 < 10 | 软失败 |

_共 21 条失败，仅展示前 20 条。_
