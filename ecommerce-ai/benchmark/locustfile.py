#!/usr/bin/env python3
"""Locust 压测场景（项目B ecommerce-ai，端口 8002）。

运行（需先安装 locust：pip install locust）：
    # headless 模式，10 用户、每秒孵化 5、运行 60 秒
    locust -f benchmark/locustfile.py --headless -u 10 -r 5 -t 60s

    # 指定压测目标（默认 http://localhost:8002）
    set LOCUST_HOST=http://localhost:8002   # Windows
    export LOCUST_HOST=http://localhost:8002 # Linux/macOS

用户权重（weight 越大被选中概率越高）：
    - ProductUser  : 商品查询（纯内存，安全，权重 5）
    - MaterialUser : 素材检索（纯内存，安全，权重 3）
    - HealthUser   : 健康检查（纯内存，安全，权重 1）
    - ChatUser     : 流式问答（SSE，消耗 LLM token，权重 0 = 默认不参与压测）

说明：
    - 本项目 /api/catalog/product 为 POST（JSON body），GET 返回 405；
      此处按真实契约使用 POST，避免压到 405。
    - /api/catalog/materials 的 GET 会忽略 keyword 参数（服务端仅列出全部），
      这里仍按任务约定的查询形态访问，返回 200 且为纯内存。
"""

from __future__ import annotations

import os

from locust import HttpUser, between, task

HOST = os.getenv("LOCUST_HOST", "http://localhost:8002")


class BaseUser(HttpUser):
    """公共基类：统一 host 与等待策略。"""

    host = HOST
    wait_time = between(0.05, 0.2)  # 50~200ms，模拟较密集的用户请求


class ProductUser(BaseUser):
    """商品查询：纯内存查表，无 I/O，压测安全。"""

    weight = 5

    @task
    def get_product(self) -> None:
        # 真实契约是 POST + JSON body
        self.client.post("/api/catalog/product", json={"model": "DTZ1352"})


class MaterialUser(BaseUser):
    """素材检索：纯内存模糊匹配，压测安全。"""

    weight = 3

    @task
    def search_material(self) -> None:
        self.client.get("/api/catalog/materials", params={"keyword": "DTZ1352"})


class HealthUser(BaseUser):
    """健康检查：轻量，压测安全。"""

    weight = 1

    @task
    def health(self) -> None:
        self.client.get("/api/health")


class ChatUser(BaseUser):
    """流式问答：SSE，会消耗 LLM token 与额度。

    默认 weight = 0，Locust 不会调度该用户；如需压测请显式改为 >0，
    并注意这会真实调用大模型、产生费用与速率限制。
    """

    weight = 0

    @task
    def chat_stream(self) -> None:
        # stream=True 以 SSE 方式读取；catch_response 手动标记成功/失败
        with self.client.post(
            "/api/chat/stream",
            json={"question": "DTZ1352 的单价和交期是多少？", "mode": "fast"},
            stream=True,
            catch_response=True,
            timeout=60,
        ) as resp:
            try:
                ok = False
                for raw in resp.iter_lines():
                    if raw:
                        ok = True
                        break
                resp.success() if ok else resp.failure("空响应流")
            except Exception as exc:  # noqa: BLE001
                resp.failure(str(exc))