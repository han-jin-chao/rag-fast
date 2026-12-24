# 测试说明

## 运行

在项目根目录执行：

```bash
python -m pytest tests/ -v
```

## 环境要求

- Python 3.11+
- 仅依赖 pytest（`python -m pip install pytest`）
- `tests/conftest.py` 会隔离 Milvus / LLM / 网络等外部依赖，
  无需启动任何服务，也不会读写真实配置或数据库。

## 覆盖范围

| 文件 | 覆盖模块 |
| --- | --- |
| test_domain.py | meter_kb/domain.py |
| test_dataset.py | meter_kb/ragas_eval/dataset.py |
| test_gate.py | meter_kb/ragas_eval/gate.py |
| test_store.py | meter_kb/ragas_eval/store.py |
| test_evaluation.py | meter_kb/evaluation.py |
| test_config.py | meter_kb/config.py |
| test_retriever.py | meter_kb/retriever.py |