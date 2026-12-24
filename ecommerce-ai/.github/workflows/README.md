# ecommerce-ai CI 流水线说明

本目录为项目B（`ecommerce-ai`）的 GitHub Actions 工作流。三条流水线各自独立，
仅在与自身相关的路径发生改动时触发，互不干扰；全部只做「质量门禁」，不触碰现有服务。

> 说明：工作流文件位于 `ecommerce-ai/.github/workflows/`，路径过滤器中的
> `ecommerce-ai/**`、`ecommerce-ai/front/**`、`ecommerce-ai/backend/**` 均相对于**仓库根目录**。

## 流水线一览

| 文件 | 用途 | 触发条件 | 关键步骤 |
| --- | --- | --- | --- |
| `ci-python.yml` | Python 侧质量门禁（`ecom_kb` 包 + `service`） | push / PR → `main`，路径含 `ecommerce-ai/**` | 安装依赖 → `ruff` 正确性检查 → `pytest` → 冒烟测试 |
| `ci-frontend.yml` | 前端构建校验（React + Vite + TS） | push / PR → `main`，路径含 `ecommerce-ai/front/**` | `npm ci` → `npm run build` |
| `ci-backend.yml` | 后端编译校验（Spring Boot 3.2 / Java 17） | push / PR → `main`，路径含 `ecommerce-ai/backend/**` | `mvn -B -q compile`（跳过测试） |

## 各流水线详情

### 1. ci-python.yml — Python 质量门禁
- **环境**：ubuntu-latest + Python 3.12，启用 pip 缓存（基于 `requirements.txt`）。
- **依赖**：安装 `ecommerce-ai/requirements.txt`，并额外装 `pytest`、`ruff`。
- **Lint**：`ruff check . --select E9,F63,F7,F82`
  —— 只卡「正确性」类错误（语法错误 / 非法断言 / 未定义名等），**不**启用历史风格规则，避免误伤既有代码。
- **测试**：`pytest tests/ -v`，带 `tests/` 目录存在性判断（目录由其他模块维护，不存在则跳过）。
- **冒烟**：`python -c "from ecom_kb.products import query_product; assert query_product('DTZ1352')"`，
  验证核心数据底座可导入且按型号查询返回非空。

### 2. ci-frontend.yml — 前端构建校验
- **环境**：ubuntu-latest + Node 20，启用 npm 缓存（基于 `front/package-lock.json`）。
- **步骤**：`npm ci` 安装锁定依赖 → `npm run build`（内部执行 `tsc --noEmit && vite build`，同时校验类型与产物）。

### 3. ci-backend.yml — 后端编译校验
- **环境**：ubuntu-latest + Temurin JDK 17，启用 Maven 缓存。
- **步骤**：`mvn -B -q compile`，仅做编译校验。
- **为何跳过测试**：后端单测依赖 SQL Server / Redis 等中间件，CI 环境不具备，故只编译。

## 本地复现

在 `ecommerce-ai/` 目录下分别执行：

```bash
# 1) Python
python -m pip install -r requirements.txt pytest ruff
ruff check . --select E9,F63,F7,F82
pytest tests/ -v                       # tests/ 不存在则跳过
python -c "from ecom_kb.products import query_product; assert query_product('DTZ1352')"

# 2) 前端
cd front
npm ci
npm run build

# 3) 后端
cd backend
mvn -B -q compile
```

## 本地校验工作流语法

```bash
# 方式一：actionlint（推荐，需先安装）
actionlint ecommerce-ai/.github/workflows/*.yml

# 方式二：PyYAML 解析（仅验证 YAML 语法）
python -c "import yaml,glob;[yaml.safe_load(open(f,encoding='utf-8')) for f in glob.glob('ecommerce-ai/.github/workflows/*.yml')];print('yaml ok')"
```