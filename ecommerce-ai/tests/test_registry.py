"""ecom_kb.registry 注册中心测试。

覆盖：MCP 服务注册/心跳/注销/列表/TTL 过期、Agent 集群节点注册/心跳/过滤、
路由规则增删查、三种路由策略（round_robin / weighted_random / least_used）、
调用日志环形缓冲上限、落盘与加载（tmp_path 隔离，绝不写真实 data/registry.json）。
"""

from __future__ import annotations

import time

import pytest

import ecom_kb.registry as registry_module
from ecom_kb.registry import Registry


# ---------------------------- MCP 服务注册 ---------------------------- #
def test_register_mcp_defaults(tmp_registry_file):
    reg = Registry()
    record = reg.register_mcp({"serverName": "s1", "tools": ["a", "b"]})
    assert record["serverName"] == "s1"
    assert record["displayName"] == "s1"
    assert record["transport"] == "stdio"
    assert record["authType"] == "none"
    assert record["toolCount"] == 2
    assert record["status"] == "UP"
    assert record["enabled"] == 1


def test_register_mcp_custom_fields(tmp_registry_file):
    reg = Registry()
    record = reg.register_mcp({
        "serverName": "s2", "displayName": "电商工具", "transport": "streamable_http",
        "endpoint": "http://mcp:8766/mcp", "authType": "bearer", "tools": ["x"],
        "enabled": False, "metadata": {"k": "v"},
    })
    assert record["displayName"] == "电商工具"
    assert record["transport"] == "streamable_http"
    assert record["endpoint"] == "http://mcp:8766/mcp"
    assert record["authType"] == "bearer"
    assert record["enabled"] == 0
    assert record["metadata"] == {"k": "v"}


def test_register_mcp_empty_name_raises(tmp_registry_file):
    reg = Registry()
    with pytest.raises(ValueError):
        reg.register_mcp({"serverName": ""})
    with pytest.raises(ValueError):
        reg.register_mcp({"serverName": "   "})


def test_heartbeat_mcp_updates(tmp_registry_file):
    reg = Registry()
    reg.register_mcp({"serverName": "s1", "tools": ["a", "b"]})
    updated = reg.heartbeat_mcp("s1", {"tools": ["c"], "status": "DEGRADED"})
    assert updated["tools"] == ["c"]
    assert updated["toolCount"] == 1
    assert updated["status"] == "DEGRADED"
    assert "heartbeatAt" in updated


def test_heartbeat_mcp_unknown_raises(tmp_registry_file):
    reg = Registry()
    with pytest.raises(KeyError):
        reg.heartbeat_mcp("ghost")


def test_unregister_mcp_returns_bool(tmp_registry_file):
    reg = Registry()
    reg.register_mcp({"serverName": "s1"})
    assert reg.unregister_mcp("s1") is True
    assert reg.unregister_mcp("s1") is False


def test_list_mcp_sorted(tmp_registry_file):
    reg = Registry()
    reg.register_mcp({"serverName": "b"})
    reg.register_mcp({"serverName": "a"})
    names = [s["serverName"] for s in reg.list_mcp()]
    assert names == ["a", "b"]


def test_get_mcp_none(tmp_registry_file):
    assert Registry().get_mcp("ghost") is None


def test_expire_mcp_marks_down(tmp_registry_file, monkeypatch):
    monkeypatch.setattr(registry_module, "MCP_HEARTBEAT_TTL", 1)
    reg = Registry()
    reg.register_mcp({"serverName": "s1"})
    reg.mcp_servers["s1"]["lastHeartbeat"] = time.time() - 100
    assert reg.get_mcp("s1")["status"] == "DOWN"


# ---------------------------- 集群节点 ---------------------------- #
def test_register_node_defaults(tmp_registry_file):
    reg = Registry()
    record = reg.register_node({"nodeCode": "n1"})
    assert record["nodeCode"] == "n1"
    assert record["nodeName"] == "n1"
    assert record["agentRole"] == "service"
    assert record["weight"] == 100
    assert record["status"] == "UP"


def test_register_node_empty_code_raises(tmp_registry_file):
    reg = Registry()
    with pytest.raises(ValueError):
        reg.register_node({"nodeCode": "  "})


def test_list_nodes_filter_role(tmp_registry_file, sample_registry):
    assert [n["nodeCode"] for n in sample_registry.list_nodes(agent_role="material")] == ["n3"]
    assert [n["nodeCode"] for n in sample_registry.list_nodes(agent_role="service")] == ["n1", "n2"]


def test_list_nodes_only_up(tmp_registry_file, sample_registry):
    sample_registry.heartbeat_node("n1", {"status": "DOWN"})
    assert [n["nodeCode"] for n in sample_registry.list_nodes(only_up=True)] == ["n2", "n3"]


def test_heartbeat_node_updates(tmp_registry_file, sample_registry):
    updated = sample_registry.heartbeat_node("n1", {"version": "2.0", "weight": 50})
    assert updated["version"] == "2.0"
    assert updated["weight"] == 50


def test_heartbeat_node_unknown_raises(tmp_registry_file, sample_registry):
    with pytest.raises(KeyError):
        sample_registry.heartbeat_node("ghost")


def test_unregister_node_returns_bool(tmp_registry_file, sample_registry):
    assert sample_registry.unregister_node("n1") is True
    assert sample_registry.unregister_node("n1") is False


def test_expire_nodes_marks_down(tmp_registry_file, monkeypatch):
    monkeypatch.setattr(registry_module, "CLUSTER_HEARTBEAT_TTL", 1)
    reg = Registry()
    reg.register_node({"nodeCode": "n1"})
    reg.nodes["n1"]["lastHeartbeat"] = time.time() - 100
    assert reg.list_nodes()[0]["status"] == "DOWN"


# ---------------------------- 路由规则 ---------------------------- #
def test_save_route_defaults_and_lower(tmp_registry_file):
    reg = Registry()
    record = reg.save_route({"routeKey": "r1", "strategy": "ROUND_ROBIN"})
    assert record["strategy"] == "round_robin"
    assert record["enabled"] == 1
    assert record["agentRole"] == ""


def test_save_route_empty_key_raises(tmp_registry_file):
    reg = Registry()
    with pytest.raises(ValueError):
        reg.save_route({"routeKey": "  "})


def test_list_routes_sorted(tmp_registry_file):
    reg = Registry()
    reg.save_route({"routeKey": "r2"})
    reg.save_route({"routeKey": "r1"})
    assert [r["routeKey"] for r in reg.list_routes()] == ["r1", "r2"]


def test_delete_route_returns_bool(tmp_registry_file):
    reg = Registry()
    reg.save_route({"routeKey": "r1"})
    assert reg.delete_route("r1") is True
    assert reg.delete_route("r1") is False


# ---------------------------- 路由策略 ---------------------------- #
def test_dispatch_round_robin_cycles(tmp_registry_file, sample_registry):
    picks = [sample_registry.dispatch("ask")["nodeCode"] for _ in range(4)]
    assert picks == ["n1", "n2", "n1", "n2"]


def test_dispatch_weighted_random_member(tmp_registry_file, sample_registry):
    sample_registry.save_route({"routeKey": "wr", "strategy": "weighted_random",
                                "agentRole": "service"})
    result = sample_registry.dispatch("wr")
    assert result["nodeCode"] in {"n1", "n2"}
    assert result["strategy"] == "weighted_random"


def test_dispatch_least_used(tmp_registry_file, sample_registry):
    sample_registry.save_route({"routeKey": "ll", "strategy": "least_used",
                                "agentRole": "service"})
    n1 = sample_registry.nodes["n1"]
    sample_registry.record_call("ll", n1, "least_used")
    sample_registry.record_call("ll", n1, "least_used")
    assert sample_registry.dispatch("ll")["nodeCode"] == "n2"


def test_dispatch_unknown_route_raises(tmp_registry_file, sample_registry):
    with pytest.raises(KeyError):
        sample_registry.dispatch("missing")


def test_dispatch_no_candidates_raises(tmp_registry_file, sample_registry):
    sample_registry.save_route({"routeKey": "ghost", "agentRole": "ghost-role"})
    with pytest.raises(RuntimeError):
        sample_registry.dispatch("ghost")


def test_dispatch_fallback_role(tmp_registry_file, sample_registry):
    sample_registry.save_route({"routeKey": "fb", "agentRole": "ghost-role",
                                "fallbackRole": "service"})
    assert sample_registry.dispatch("fb")["nodeCode"] in {"n1", "n2"}


def test_dispatch_disabled_route_raises(tmp_registry_file, sample_registry):
    sample_registry.save_route({"routeKey": "off", "agentRole": "service", "enabled": False})
    with pytest.raises(KeyError):
        sample_registry.dispatch("off")


# ---------------------------- 调用日志环形缓冲 ---------------------------- #
def test_record_call_ring_buffer(tmp_registry_file, monkeypatch):
    monkeypatch.setattr(registry_module, "CLUSTER_LOG_MAX", 3)
    reg = Registry()
    node = {"nodeCode": "n1", "agentRole": "service"}
    for i in range(5):
        reg.record_call("r", node, "round_robin", task=f"t{i}")
    assert len(reg.call_logs) == 3
    assert [log["task"] for log in reg.call_logs] == ["t2", "t3", "t4"]


def test_record_call_truncates_task(tmp_registry_file, sample_registry):
    log = sample_registry.record_call("r", sample_registry.nodes["n1"], "round_robin",
                                      task="x" * 600)
    assert len(log["task"]) == 500


# ---------------------------- 落盘 / 加载 ---------------------------- #
def test_persistence_save_and_load(tmp_registry_file):
    reg = Registry()
    reg.register_mcp({"serverName": "s1", "tools": ["a"]})
    reg.register_node({"nodeCode": "n1", "agentRole": "service"})
    reg.save_route({"routeKey": "ask", "agentRole": "service"})
    reg.save()
    assert tmp_registry_file.exists()

    reloaded = Registry()
    assert reloaded.get_mcp("s1")["toolCount"] == 1
    assert [n["nodeCode"] for n in reloaded.list_nodes()] == ["n1"]
    assert [r["routeKey"] for r in reloaded.list_routes()] == ["ask"]


def test_load_missing_file_is_empty(tmp_registry_file):
    reg = Registry()
    assert reg.list_mcp() == []
    assert reg.list_nodes() == []
    assert reg.list_routes() == []


# ---------------------------- 统计 ---------------------------- #
def test_cluster_stats(tmp_registry_file, sample_registry):
    stats = sample_registry.cluster_stats()
    assert stats["nodeTotal"] == 3
    assert stats["nodeUp"] == 3
    assert stats["byRole"] == {"service": 2, "material": 1}
    assert stats["routeTotal"] == 1


def test_mcp_stats(tmp_registry_file):
    reg = Registry()
    reg.register_mcp({"serverName": "s1", "tools": ["a", "b"]})
    reg.register_mcp({"serverName": "s2", "tools": ["c"]})
    stats = reg.mcp_stats()
    assert stats["serverTotal"] == 2
    assert stats["toolTotal"] == 3
    assert stats["serverUp"] == 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__, "-v"]))