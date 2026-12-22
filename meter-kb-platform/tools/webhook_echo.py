"""通用 Webhook 回显服务：模拟企业自建 SaaS / 工单系统的回调接收端。

设备通讯模块的「通用 Webhook」渠道可把告警与测试报告投递到这里，
用于在无真实飞书凭证的环境下验证端到端推送链路（接入 → 投递 → 审计）。

仅监听容器内网与本机 8899 端口，不鉴权、不持久化，仅打印收到的报文。
"""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BIND = ("0.0.0.0", 8899)


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        try:
            payload = json.loads(raw.decode("utf-8") or "{}")
        except Exception:
            payload = {"raw": raw.decode("utf-8", "replace")}
        print("[webhook-echo] %s %s -> %s" % (self.command, self.path, json.dumps(payload, ensure_ascii=False)))
        body = json.dumps({"code": 0, "msg": "ok", "received": payload}, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        pass


if __name__ == "__main__":
    print("[webhook-echo] listening on %s:%s" % BIND)
    ThreadingHTTPServer(BIND, Handler).serve_forever()
