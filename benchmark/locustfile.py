"""Locust 压测场景：检索 / 健康检查 / 流式问答。

安装：  pip install locust
运行：  locust -f benchmark/locustfile.py
        # 指定目标服务（默认 http://localhost:8001）
        set LOCUST_HOST=http://localhost:8001   # Windows
        export LOCUST_HOST=http://localhost:8001  # Linux/macOS
        locust -f benchmark/locustfile.py --headless -u 20 -r 5 --run-time 30s

场景说明：
  - RetrievalUser : POST /search，模拟并发检索用户，统计 P50/P95/P99 与 RPS。
                    纯检索不调用 LLM，压测安全、不消耗 token。
  - HealthUser    : GET /health，测基础承载能力。
  - ChatUser      : POST /chat 流式问答（SSE）。⚠️ 会消耗 LLM token，默认不参与，
                    需要时用 --class-picker 或 -H 手动开启。

真实路由说明：FastAPI ai-service 的检索路由是 POST /search（字段 query）；
若压测的是把检索挂在 /knowledge/search 的网关，请改 RETRIEVAL_PATH / RETRIEVAL_FIELD。
"""

import os

from locust import HttpUser, between, task

# 目标服务地址：从环境变量读取，默认本地 8001
HOST = os.getenv("LOCUST_HOST", "http://localhost:8001")

# 检索接口路径与字段（FastAPI ai-service 真实路由为 /search + query）
RETRIEVAL_PATH = os.getenv("RETRIEVAL_PATH", "/search")
RETRIEVAL_FIELD = os.getenv("RETRIEVAL_FIELD", "query")

# 检索问题池：轮换提问，避免每次都命中同一缓存/同一结果
QUESTIONS = [
    "DL/T 645 通信规约的帧格式是怎样的？",
    "智能电表常见故障码 Err-01 到 Err-12 分别代表什么？",
    "电表选型时准确度等级和电流规格怎么选？",
    "用电信息采集系统的三层架构是什么？",
    "集中器离线应该怎么排查？",
    "DL/T 645 控制码 01H 和 02H 的区别？",
    "失压报警和失流报警的判定条件是什么？",
    "三相四线智能电表的额定电压和最大电流典型值是多少？",
]


class RetrievalUser(HttpUser):
    """检索压测：并发调用 /search，统计检索接口的延迟分位与 RPS。"""

    host = HOST
    wait_time = between(0.05, 0.3)
    weight = 3

    def on_start(self):
        self._i = 0

    @task
    def search(self):
        question = QUESTIONS[self._i % len(QUESTIONS)]
        self._i += 1
        self.client.post(
            RETRIEVAL_PATH,
            json={RETRIEVAL_FIELD: question, "mode": "fast"},
            name="POST /search (检索)",
            timeout=60,
        )


class HealthUser(HttpUser):
    """健康检查压测：高频 GET /health，测基础承载。"""

    host = HOST
    wait_time = between(0.01, 0.1)
    weight = 1

    @task
    def health(self):
        self.client.get("/health", name="GET /health", timeout=10)


class ChatUser(HttpUser):
    """问答压测（可选）：POST /chat 流式读取 SSE。

    ⚠️ 该场景会真实调用 LLM，消耗 token 与配额，默认权重为 0（不参与）。
    需要时把 weight 调大，或用 locust 的 --class-picker 单独勾选本类。
    """

    host = HOST
    wait_time = between(2, 5)
    weight = 0

    @task
    def chat(self):
        payload = {
            "thread_id": f"bench-{self.user_id}",
            "question": "DL/T 645 通信规约的帧格式是怎样的？",
            "mode": "auto",
        }
        # stream=True：边读边算响应时间，读完整个 SSE 流才结束计时
        with self.client.post(
            "/chat",
            json=payload,
            stream=True,
            timeout=180,
            name="POST /chat (流式问答)",
        ) as resp:
            for _line in resp.iter_lines():
                # 逐行消费 SSE，确保读到 done/error 事件
                pass