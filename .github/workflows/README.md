# CI 流水线说明

本目录为项目自动化的质量门禁，共 3 条流水线，按技术栈拆分、互不阻塞。
所有流水线仅在 `main` 分支的 push / pull_request 时触发，且遵循「最小权限」（`contents: read`）。

| 流水线 | 文件 | 技术栈 | 作用 |
| --- | --- | --- | --- |
| CI · Python | `ci-python.yml` | Python 3.12 | 静态检查（Ruff）+ 单元测试（pytest）+ 评测冒烟 |
| CI · Frontend | `ci-frontend.yml` | Node 20 | 依赖安装 + 类型检查 + 前端构建 |
| CI · Backend | `ci-backend.yml` | Java 17 / Maven | 后端编译检查（跳过测试） |

---

## 1. CI · Python（`ci-python.yml`）

- **触发条件**：`push` / `pull_request` 到 `main`（无路径过滤，任何改动都会跑）。
- **执行步骤**：
  1. `actions/checkout@v4` 检出代码；
  2. `actions/setup-python@v5` 安装 Python 3.12，并缓存 pip（缓存键基于 `meter-kb-platform/ai-service/requirements.txt`）；
  3. 安装依赖：`pip install -r meter-kb-platform/ai-service/requirements.txt` + `pytest` + `ruff`；
  4. `ruff check --select E9,F63,F7,F82 .` —— 只卡**正确性**类错误（语法错误、未定义名、重定义等）；
  5. `pytest tests/ -v` —— 运行单元测试（`tests/` 目录不存在时打印告警并跳过，待测试用例合入后自动生效）；
  6. 评测冒烟：导入 `meter_kb.ragas_eval.dataset`，在临时目录内构造 → 保存 → 重新加载一个数据集并断言用例数，验证评测数据集模块可用。
- **不依赖外部服务**：测试与冒烟均不连接 Milvus / LLM / 网络。
- **本地复现**（仓库根目录执行）：

  ```bash
  python -m pip install -r meter-kb-platform/ai-service/requirements.txt pytest ruff
  python -m ruff check --no-cache --select E9,F63,F7,F82 .
  python -m pytest tests/ -v
  ```

> 说明：仓库历史代码存在较多风格类告警（行宽、import 排序等），因此 Ruff 门禁只启用正确性规则集，
> 避免因历史遗留问题误伤构建；如需全面风格检查，可本地执行 `ruff check .`。

---

## 2. CI · Frontend（`ci-frontend.yml`）

- **触发条件**：`push` / `pull_request` 到 `main`，且改动路径包含 `meter-kb-platform/front/**`（含本 workflow 文件自身）。
- **执行步骤**：
  1. `actions/checkout@v4`；
  2. `actions/setup-node@v4` 安装 Node 20，并缓存 npm（缓存键基于 `meter-kb-platform/front/package-lock.json`）；
  3. `npm ci` 安装依赖；
  4. `npm run build` —— 即 `tsc --noEmit && vite build`（TypeScript 类型检查 + Vite 产物构建）。
- **本地复现**：

  ```bash
  cd meter-kb-platform/front
  npm ci
  npm run build
  ```

---

## 3. CI · Backend（`ci-backend.yml`）

- **触发条件**：`push` / `pull_request` 到 `main`，且改动路径包含 `meter-kb-platform/backend/**`（含本 workflow 文件自身）。
- **执行步骤**：
  1. `actions/checkout@v4`；
  2. `actions/setup-java@v4` 安装 Temurin JDK 17，并缓存 Maven；
  3. `mvn -B -q compile` —— 仅做编译检查。
- **为何跳过测试**：后端测试依赖 SQL Server / Redis 等外部服务，CI 环境不启动这些服务，故只保留编译门禁。
- **本地复现**：

  ```bash
  cd meter-kb-platform/backend
  mvn -B -q compile
  ```

---

## 本地快速自检（可选）

在合并前，可在本地用 [actionlint](https://github.com/rhysd/actionlint) 校验 workflow 语法：

```bash
actionlint
```

或用 Python 解析 YAML（仅校验语法，不校验 Action 语义）：

```bash
python -c "import yaml, glob; [yaml.safe_load(open(f, encoding='utf-8')) for f in glob.glob('.github/workflows/*.yml')]; print('workflow YAML OK')"
```