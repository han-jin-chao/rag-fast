# ecommerce-ai 测试套件

面向项目B（工业品 AI 销售平台）的 pytest 测试套件，目标是在**不依赖任何外部服务**
（Milvus / LLM / 网络 / 数据库）的前提下，把纯逻辑与可 mock 模块测到“生产级”门槛。

## 运行方式

```bash
cd ecommerce-ai
python -m pytest tests/ -v
```

只依赖 `pytest`（以及为驱动 FastAPI TestClient 而需要的 `fastapi` + `httpx`）。
缺失的重型依赖（llama-index / langgraph / langchain / milvus 等）由
`tests/conftest.py` 在收集阶段注入轻量替身（stub），真实调用一律通过
`monkeypatch` 替换为确定性 mock。

## 目录结构

```
tests/
  conftest.py              # 依赖替身 + 通用 fixture（临时路径 / 样例 registry / mock state / TestClient）
  test_products.py         # ecom_kb.products：商品 / 素材 / 销售记录（内存数据）
  test_config.py           # ecom_kb.config：常量、frozen 配置、_env、运行时配置热更新与落盘
  test_registry.py         # ecom_kb.registry：MCP 注册 / 集群节点 / 路由策略 / 环形日志 / 落盘加载
  test_multiagent_core.py  # ecom_kb.multiagent.core：决策结构 / 路由分支 / 各节点 / MAX_ITERATIONS
  test_retriever.py        # ecom_kb.retriever：按模式构建与检索（mock rerank / FakeIndex）
  test_catalog_router.py   # service.routers.catalog：商品 / 素材接口（FastAPI TestClient）
pytest.ini                 # testpaths=tests、pythonpath=.、警告过滤
```

## 覆盖要点

- **边界与异常**：空输入、缺失字段、未知型号 / 关键词、非法枚举、空路由、无可用节点、
  TTL 过期、损坏的配置文件、类型转换失败等均有真实断言。
- **完全离线**：不落真实 `data/registry.json`（注册表落盘路径用 `tmp_path` 重定向），
  不发起任何 LLM / Embedding / Milvus / rerank 网络请求。
- **确定性**：所有随机 / 外部调用均以 monkeypatch 固定，结果可复现。

## 说明

- `pytest.ini` 中的 `filterwarnings` 压制第三方库的弃用与噪声告警，使输出聚焦本项目断言。
- 若在干净环境中运行，建议先 `pip install pytest fastapi httpx`（其余依赖会被 stub 隔离）。