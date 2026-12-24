"""MCP 注册中心 + Agent 集群路由（项目B 治理层）。

职责：
  1. MCP 服务注册：记录各 MCP Server 的传输方式、端点、协议版本、鉴权方式、
     工具清单与健康状态，支持 TTL 过期剔除；
  2. Agent 集群节点注册：节点上报心跳，按权重/轮询/最少调用选择目标节点；
     dispatch 选节点前做主动探活（心跳超 TTL 立即摘除并顺延，记录失败转移次数）；
  3. 路由规则：route_key -> strategy（round_robin / weighted_random / least_used）；
  4. 调用日志：内存环形缓冲，供统计与排障，可按需落盘。

持久化：进程退出前写 data/registry.json，重启时自动恢复（可选，文件缺失即空表）。
线程安全：全部读写在 asyncio 单线程事件循环内完成，仅在文件 IO 处加锁。
"""

from __future__ import annotations

import json
import random
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any

from .config import (
    CLUSTER_DEFAULT_STRATEGY,
    CLUSTER_HEARTBEAT_TTL,
    CLUSTER_LOG_MAX,
    MCP_HEARTBEAT_TTL,
    MCP_PROTOCOL_VERSION,
    REGISTRY_FILE,
)

_lock = threading.Lock()
_save_lock = threading.Lock()


def _now() -> float:
    return time.time()


def _ts() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


class Registry:
    """进程内注册表：MCP 服务 + Agent 集群节点 + 路由 + 调用日志。"""

    def __init__(self) -> None:
        self.mcp_servers: dict[str, dict] = {}
        self.nodes: dict[str, dict] = {}
        self.routes: dict[str, dict] = {}
        self.call_logs: deque[dict] = deque(maxlen=CLUSTER_LOG_MAX)
        self._rr_cursor: dict[str, int] = {}
        # 主动探活失败转移计数：dispatch 选节点时因心跳超时被摘除的次数累计
        self.failover_total = 0
        self.loaded = False

    # ==================== 持久化 ====================

    def _ensure_loaded(self) -> None:
        if self.loaded:
            return
        self.loaded = True
        path = Path(REGISTRY_FILE)
        if not path.is_file():
            return
        try:
            with _lock:
                data = json.loads(path.read_text(encoding="utf-8"))
            self.mcp_servers = data.get("mcpServers", {})
            self.nodes = data.get("nodes", {})
            self.routes = data.get("routes", {})
        except Exception:  # noqa: BLE001
            pass

    def save(self) -> None:
        """落盘当前注册表（原子写，失败不影响主流程）。"""
        try:
            path = Path(REGISTRY_FILE)
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".json.tmp")
            with _save_lock, _lock:
                payload = {
                    "savedAt": _ts(),
                    "mcpServers": self.mcp_servers,
                    "nodes": self.nodes,
                    "routes": self.routes,
                }
                tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(path)
        except Exception:  # noqa: BLE001
            pass

    # ==================== MCP 服务注册 ====================

    def register_mcp(self, payload: dict) -> dict:
        self._ensure_loaded()
        name = str(payload.get("serverName") or "").strip()
        if not name:
            raise ValueError("serverName 不能为空")
        record = {
            "serverName": name,
            "displayName": payload.get("displayName") or name,
            "transport": payload.get("transport") or "stdio",
            "endpoint": payload.get("endpoint") or "",
            "protocolVersion": payload.get("protocolVersion") or MCP_PROTOCOL_VERSION,
            "authType": payload.get("authType") or "none",
            "tools": list(payload.get("tools") or []),
            "toolCount": len(payload.get("tools") or []),
            "enabled": 1 if payload.get("enabled", True) else 0,
            "status": "UP",
            "registeredAt": _ts(),
            "lastHeartbeat": _now(),
            "metadata": payload.get("metadata") or {},
        }
        with _lock:
            self.mcp_servers[name] = record
        self.save()
        return record

    def heartbeat_mcp(self, server_name: str, payload: dict | None = None) -> dict:
        self._ensure_loaded()
        with _lock:
            record = self.mcp_servers.get(server_name)
            if record is None:
                raise KeyError(f"MCP 服务未注册：{server_name}")
            payload = payload or {}
            if "tools" in payload:
                record["tools"] = list(payload.get("tools") or [])
                record["toolCount"] = len(record["tools"])
            if payload.get("status"):
                record["status"] = payload["status"]
            record["lastHeartbeat"] = _now()
            record["heartbeatAt"] = _ts()
        self.save()
        return record

    def unregister_mcp(self, server_name: str) -> bool:
        self._ensure_loaded()
        with _lock:
            existed = self.mcp_servers.pop(server_name, None) is not None
        if existed:
            self.save()
        return existed

    def list_mcp(self) -> list[dict]:
        self._ensure_loaded()
        self._expire_mcp()
        with _lock:
            return sorted(self.mcp_servers.values(), key=lambda x: x["serverName"])

    def get_mcp(self, server_name: str) -> dict | None:
        self._ensure_loaded()
        self._expire_mcp()
        with _lock:
            return self.mcp_servers.get(server_name)

    def _expire_mcp(self) -> None:
        """TTL 过期剔除：心跳超时标记 DOWN，不物理删除，便于追溯。"""
        now = _now()
        with _lock:
            for record in self.mcp_servers.values():
                last = record.get("lastHeartbeat") or 0
                if now - last > MCP_HEARTBEAT_TTL and record.get("status") == "UP":
                    record["status"] = "DOWN"

    # ==================== Agent 集群节点 ====================

    def register_node(self, payload: dict) -> dict:
        self._ensure_loaded()
        code = str(payload.get("nodeCode") or "").strip()
        if not code:
            raise ValueError("nodeCode 不能为空")
        record = {
            "nodeCode": code,
            "nodeName": payload.get("nodeName") or code,
            "agentRole": payload.get("agentRole") or "service",
            "endpoint": payload.get("endpoint") or "",
            "version": payload.get("version") or "1.0.0",
            "weight": int(payload.get("weight") or 100),
            "status": payload.get("status") or "UP",
            "toolNames": list(payload.get("toolNames") or []),
            "tags": payload.get("tags") or [],
            "registeredAt": _ts(),
            "lastHeartbeat": _now(),
        }
        with _lock:
            self.nodes[code] = record
        self.save()
        return record

    def heartbeat_node(self, node_code: str, payload: dict | None = None) -> dict:
        self._ensure_loaded()
        payload = payload or {}
        with _lock:
            record = self.nodes.get(node_code)
            if record is None:
                raise KeyError(f"节点未注册：{node_code}")
            for key in ("version", "endpoint", "agentRole", "status"):
                if payload.get(key) is not None:
                    record[key] = payload[key]
            if "weight" in payload and payload["weight"] is not None:
                record["weight"] = int(payload["weight"])
            if "toolNames" in payload:
                record["toolNames"] = list(payload.get("toolNames") or [])
            record["lastHeartbeat"] = _now()
            record["heartbeatAt"] = _ts()
        self.save()
        return record

    def unregister_node(self, node_code: str) -> bool:
        self._ensure_loaded()
        with _lock:
            existed = self.nodes.pop(node_code, None) is not None
        if existed:
            self.save()
        return existed

    def list_nodes(self, agent_role: str | None = None, only_up: bool = False) -> list[dict]:
        self._ensure_loaded()
        self._expire_nodes()
        with _lock:
            nodes = list(self.nodes.values())
        if agent_role:
            nodes = [n for n in nodes if n.get("agentRole") == agent_role]
        if only_up:
            nodes = [n for n in nodes if n.get("status") == "UP"]
        return sorted(nodes, key=lambda x: x["nodeCode"])

    def _expire_nodes(self) -> None:
        now = _now()
        with _lock:
            for record in self.nodes.values():
                last = record.get("lastHeartbeat") or 0
                if now - last > CLUSTER_HEARTBEAT_TTL and record.get("status") == "UP":
                    record["status"] = "DOWN"

    # -------------------- 主动探活（dispatch 前置健康检查） --------------------

    def is_healthy(self, node: dict, now: float | None = None) -> bool:
        """节点健康判定：状态 UP 且心跳未超过 CLUSTER_HEARTBEAT_TTL。"""
        if node.get("status") != "UP":
            return False
        last = float(node.get("lastHeartbeat") or 0)
        return (now if now is not None else _now()) - last <= CLUSTER_HEARTBEAT_TTL

    def _evict_node(self, node: dict, now: float | None = None) -> None:
        """摘除不可用节点：标记 DOWN 并记录原因（不物理删除，便于追溯）。"""
        code = node.get("nodeCode", "")
        now = now if now is not None else _now()
        last = float(node.get("lastHeartbeat") or 0)
        reason = (f"heartbeat timeout > {CLUSTER_HEARTBEAT_TTL}s"
                  if now - last > CLUSTER_HEARTBEAT_TTL else f"status={node.get('status')}")
        with _lock:
            record = self.nodes.get(code, node)
            record["status"] = "DOWN"
            record["downReason"] = reason
            record["downAt"] = _ts()

    def _pick_healthy(self, nodes: list[dict], route_key: str,
                      strategy: str) -> tuple[dict | None, int, list[str]]:
        """按策略选节点并做健康探测：命中不健康节点则摘除并顺延下一个。

        返回 (节点, 失败转移次数, 被摘除的节点编码列表)；候选全部不可用时节点为 None。
        """
        pool = list(nodes)
        removed: list[str] = []
        failovers = 0
        now = _now()
        while pool:
            if strategy == "weighted_random":
                node = self._weighted_random(pool)
            elif strategy == "least_used":
                node = self._least_used(pool, route_key)
            else:
                node = self._round_robin(pool, route_key)
            if self.is_healthy(node, now):
                return node, failovers, removed
            self._evict_node(node, now)
            removed.append(str(node.get("nodeCode", "")))
            failovers += 1
            with _lock:
                self.failover_total += 1
            code = node.get("nodeCode")
            pool = [n for n in pool if n.get("nodeCode") != code]
        return None, failovers, removed

    # ==================== 路由 ====================

    def save_route(self, payload: dict) -> dict:
        self._ensure_loaded()
        key = str(payload.get("routeKey") or "").strip()
        if not key:
            raise ValueError("routeKey 不能为空")
        record = {
            "routeKey": key,
            "strategy": (payload.get("strategy") or CLUSTER_DEFAULT_STRATEGY).lower(),
            "agentRole": payload.get("agentRole") or "",
            "fallbackRole": payload.get("fallbackRole") or "",
            "enabled": 1 if payload.get("enabled", True) else 0,
            "updatedAt": _ts(),
        }
        with _lock:
            self.routes[key] = record
        self.save()
        return record

    def delete_route(self, route_key: str) -> bool:
        self._ensure_loaded()
        with _lock:
            existed = self.routes.pop(route_key, None) is not None
        if existed:
            self.save()
        return existed

    def list_routes(self) -> list[dict]:
        self._ensure_loaded()
        with _lock:
            return sorted(self.routes.values(), key=lambda x: x["routeKey"])

    def dispatch(self, route_key: str, task: str = "") -> dict:
        """按路由策略选节点（选前做主动探活），并记录调用日志。

        健康检查：心跳超过 CLUSTER_HEARTBEAT_TTL 的节点先摘除（标记 DOWN），再顺延到
        下一个候选；候选全部不可用时抛出明确错误。摘除次数计入失败转移计数。
        """
        self._ensure_loaded()
        route = self.routes.get(route_key)
        if route is None or not route.get("enabled", 1):
            raise KeyError(f"路由规则不存在或未启用：{route_key}")
        strategy = route.get("strategy") or CLUSTER_DEFAULT_STRATEGY
        self._expire_nodes()

        # 候选池：先按主角色探活选节点，全部不可用再回退到 fallbackRole（agentRole 为空表示不限角色）
        primary = route.get("agentRole") or None
        fallback = route.get("fallbackRole") or None
        roles: list[str | None] = [primary]
        if primary is not None and fallback and fallback != primary:
            roles.append(fallback)

        node: dict | None = None
        failovers = 0
        removed: list[str] = []
        for role_name in roles:
            nodes = self.list_nodes(agent_role=role_name)
            if not nodes:
                continue
            picked, skipped, evicted = self._pick_healthy(nodes, route_key, strategy)
            failovers += skipped
            removed.extend(evicted)
            if picked is not None:
                node = picked
                break
        if node is None:
            raise RuntimeError(
                f"无可用节点，路由：{route_key}"
                f"（健康探测失败：已摘除 {failovers} 个不可用节点 "
                f"[{'、'.join(removed) or '无'}]，心跳 TTL={CLUSTER_HEARTBEAT_TTL}s，"
                f"agentRole={route.get('agentRole') or 'any'}）"
            )

        self.record_call(route_key=route_key, node=node, strategy=strategy,
                         task=task, failovers=failovers)
        return {
            "routeKey": route_key,
            "strategy": strategy,
            "nodeCode": node["nodeCode"],
            "nodeName": node["nodeName"],
            "endpoint": node["endpoint"],
            "agentRole": node["agentRole"],
            "failovers": failovers,
            "removedNodes": removed,
        }

    def _round_robin(self, nodes: list[dict], key: str) -> dict:
        with _lock:
            idx = self._rr_cursor.get(key, 0)
            self._rr_cursor[key] = idx + 1
        return nodes[idx % len(nodes)]

    def _weighted_random(self, nodes: list[dict]) -> dict:
        weights = [max(1, int(n.get("weight") or 1)) for n in nodes]
        return random.choices(nodes, weights=weights, k=1)[0]

    def _least_used(self, nodes: list[dict], route_key: str) -> dict:
        usage: dict[str, int] = {}
        for log in self.call_logs:
            if log.get("routeKey") == route_key:
                usage[log.get("nodeCode", "")] = usage.get(log.get("nodeCode", ""), 0) + 1
        return min(nodes, key=lambda n: usage.get(n["nodeCode"], 0))

    # ==================== 调用日志与统计 ====================

    def record_call(self, route_key: str, node: dict, strategy: str,
                    task: str = "", success: bool = True,
                    latency_ms: int = 0, error: str = "", failovers: int = 0) -> dict:
        log = {
            "ts": _ts(),
            "routeKey": route_key,
            "nodeCode": node.get("nodeCode", ""),
            "agentRole": node.get("agentRole", ""),
            "strategy": strategy,
            "task": (task or "")[:500],
            "success": 1 if success else 0,
            "latencyMs": latency_ms,
            "error": error,
            "failovers": failovers,
        }
        with _lock:
            self.call_logs.append(log)
        return log

    def cluster_stats(self) -> dict:
        self._ensure_loaded()
        self._expire_nodes()
        with _lock:
            nodes = list(self.nodes.values())
            logs = list(self.call_logs)
        up = [n for n in nodes if n.get("status") == "UP"]
        by_role: dict[str, int] = {}
        for n in nodes:
            by_role[n.get("agentRole") or "unassigned"] = by_role.get(n.get("agentRole") or "unassigned", 0) + 1
        success = sum(1 for log in logs if log.get("success") == 1)
        return {
            "nodeTotal": len(nodes),
            "nodeUp": len(up),
            "nodeDown": len(nodes) - len(up),
            "byRole": by_role,
            "calls": len(logs),
            "successRate": round(success * 100.0 / len(logs), 2) if logs else 0.0,
            "failoverTotal": self.failover_total,
            "routeTotal": len(self.routes),
            "routes": self.list_routes(),
        }

    def mcp_stats(self) -> dict:
        servers = self.list_mcp()
        up = [s for s in servers if s.get("status") == "UP"]
        tool_total = sum(len(s.get("tools") or []) for s in servers)
        return {
            "serverTotal": len(servers),
            "serverUp": len(up),
            "serverDown": len(servers) - len(up),
            "toolTotal": tool_total,
            "protocolVersion": MCP_PROTOCOL_VERSION,
            "servers": servers,
        }


registry = Registry()