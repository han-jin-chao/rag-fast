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
# 切 Debian apt 源到阿里云，避免 deb.debian.org 在国内太慢/超时
RUN sed -i 's|deb.debian.org|mirrors.aliyun.com|g; s|security.debian.org|mirrors.aliyun.com|g' /etc/apt/sources.list 2>/dev/null || true; \
    sed -i 's|deb.debian.org|mirrors.aliyun.com|g; s|security.debian.org|mirrors.aliyun.com|g' /etc/apt/sources.list.d/debian.sources 2>/dev/null || true; \
    apt-get update && apt-get install -y --no-install-recommends \
        curl gnupg unixodbc \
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
# 腾讯云 PyPI 镜像：同步最勤（阿里云镜像对 fastapi==0.168.1 这类新版会滞后），国内也快
RUN pip install --no-cache-dir \
        -i https://mirrors.cloud.tencent.com/pypi/simple/ \
        --trusted-host mirrors.cloud.tencent.com \
        --timeout 120 --retries 5 \
        -r /app/requirements.txt

# 拷贝源码：meter_kb 包（含唯一配置文件 config.py）在 /app
COPY meter_kb /app/meter_kb
COPY meter-kb-platform/ai-service /app/ai-service

WORKDIR /app/ai-service
EXPOSE 8001

# -X utf8 保证中文输出/归档不乱码
CMD ["python", "-X", "utf8", "main.py"]
