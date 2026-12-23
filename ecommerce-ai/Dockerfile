# 项目B（ecommerce-ai）：AI 服务镜像
# 用法：docker build -f ecommerce-ai/Dockerfile -t ecom-ai:latest .
FROM hub.rat.dev/library/python:3.12-slim

WORKDIR /app

# 代理（如构建环境需要）
ARG HTTP_PROXY
ARG HTTPS_PROXY
ENV HTTP_PROXY=${HTTP_PROXY} \
    HTTPS_PROXY=${HTTPS_PROXY} \
    http_proxy=${HTTP_PROXY} \
    https_proxy=${HTTPS_PROXY}

# 先装依赖：源码不变时命中层缓存
COPY requirements.txt /app/requirements.txt
ENV UV_DEFAULT_INDEX=https://mirrors.cloud.tencent.com/pypi/simple/ \
    UV_INSECURE_HOST=mirrors.cloud.tencent.com \
    UV_NO_CACHE=1
RUN pip install --no-cache-dir uv==0.14.0 \
    && uv pip install --system -r /app/requirements.txt \
    && uv pip install --system "protobuf>=4.21,<6"

COPY . /app

WORKDIR /app

EXPOSE 8002

CMD ["python", "-X", "utf8", "-m", "uvicorn", "service.main:app", \
     "--host", "0.0.0.0", "--port", "8002"]
