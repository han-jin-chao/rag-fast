# AI 桥接服务镜像：FastAPI + meter_kb，记忆走 SQL Server（MEMORY_BACKEND=sqlserver）
# 构建上下文 = 仓库根目录（docker-compose 里 context: .），这样能 COPY 到 meter_kb 包和 config.py
FROM hub.rat.dev/library/python:3.12-slim

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

# 系统依赖：
#   unixodbc        —— pyodbc 运行时动态链接 libodbc
#   msodbcsql18     —— 微软 ODBC Driver 18 for SQL Server（连接 SQL Server 必需）
#   curl/gnupg      —— 加微软 apt 源
#   libgl1/libglib2.0-0/libsm6/libxext6/libxrender1/libxcb1
#                   —— opencv-python 动态链接的 GUI/图形运行库；缺 libGL.so.1 /
#                      libxcb.so.1 时 `import cv2` 直接失败，连带 RapidOCR 与
#                      pymupdf4llm（其导入链会拉 cv2）一起不可用，
#                      表现为「扫描页 OCR 为空、PDF 表格解析降级成纯文本」
# 切 Debian apt 源到阿里云，避免 deb.debian.org 在国内太慢/超时
RUN sed -i 's|deb.debian.org|mirrors.aliyun.com|g; s|security.debian.org|mirrors.aliyun.com|g' /etc/apt/sources.list 2>/dev/null || true; \
    sed -i 's|deb.debian.org|mirrors.aliyun.com|g; s|security.debian.org|mirrors.aliyun.com|g' /etc/apt/sources.list.d/debian.sources 2>/dev/null || true; \
    apt-get update && apt-get install -y --no-install-recommends \
        curl gnupg unixodbc \
        libgl1 libglib2.0-0 libsm6 libxext6 libxrender1 libxcb1 \
    && curl -fsSL https://packages.microsoft.com/keys/microsoft.asc \
        | gpg --dearmor -o /usr/share/keyrings/microsoft-prod.gpg \
    && echo "deb [arch=amd64 signed-by=/usr/share/keyrings/microsoft-prod.gpg] https://packages.microsoft.com/debian/12/prod bookworm main" \
        > /etc/apt/sources.list.d/mssql-release.list \
    && apt-get update \
    && ACCEPT_EULA=Y apt-get install -y msodbcsql18 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# 先装依赖：源码不变时命中层缓存，改代码不用重装几百个包
COPY meter-kb-platform/ai-service/requirements.txt /app/requirements.txt
# 用 uv 安装依赖：单二进制、并行下载、全局缓存复用，比 pip 更快更省（Python 环境由 uv 管理）
ENV UV_DEFAULT_INDEX=https://mirrors.cloud.tencent.com/pypi/simple/ \
    UV_INSECURE_HOST=mirrors.cloud.tencent.com \
    UV_NO_CACHE=1
RUN pip install --no-cache-dir uv==0.14.0 \
    && uv pip install --system -r /app/requirements.txt

# 拷贝源码：meter_kb 包（含唯一配置文件 config.py）在 /app
COPY meter_kb /app/meter_kb
COPY meter-kb-platform/ai-service /app/ai-service

WORKDIR /app/ai-service
EXPOSE 8001

# -X utf8 保证中文输出/归档不乱码
CMD ["python", "-X", "utf8", "main.py"]
