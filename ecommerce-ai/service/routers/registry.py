"""MCP 注册中心与 Agent 集群治理路由。

对外提供：
  /api/mcp/registry/**   MCP 服务注册、心跳、注销、列表、统计
  /api/cluster/nodes     Agent 集群节点注册、心跳、注销、列表
  /api/cluster/routes    路由规则增删查
  /api/cluster/dispatch  按策略选节点
  /api/cluster/stats     集群统计

鉴权：MCP 服务端配置了 MCP_AUTH_TOKEN 时，注册/心跳/注销需带
      Authorization: Bearer <token>；读取类接口不校验。
"""

from __future__ import annotations

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from ecom_kb.config import MCP_AUTH_TOKEN
from ecom_kb.registry import registry

router = APIRouter(prefix="/api", tags=["registry"])


class McpRegisterIn(BaseModel):
    serverName: str = Field(..., min_length=1)
    displayName: str | None = None
    transport: str = "stdio"
    endpoint: str = ""
    protocolVersion: str | None = None
    authType: str = "none"
    tools: list[str] = Field(default_factory=list)
    enabled: bool = True
    metadata: dict = Field(default_factory=dict)


class McpHeartbeatIn(BaseModel):
    tools: list[str] | None = None
    status: str | None = None


class NodeRegisterIn(BaseModel):
    nodeCode: str = Field(..., min_length=1)
    nodeName: str | None = None
    agentRole: str = "service"
    endpoint: str = ""
    version: str = "1.0.0"
    weight: int = 100
    status: str = "UP"
    toolNames: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)


class NodeHeartbeatIn(BaseModel):
    version: str | None = None
    endpoint: str | None = None
    agentRole: str | None = None
    status: str | None = None
    weight: int | None = None
    toolNames: list[str] | None = None


class RouteIn(BaseModel):
    routeKey: str = Field(..., min_length=1)
    strategy: str = "round_robin"
    agentRole: str = ""
    fallbackRole: str = ""
    enabled: bool = True


class DispatchIn(BaseModel):
    routeKey: str = Field(..., min_length=1)
    task: str = ""


def _guard(authorization: str | None) -> None:
    """写操作鉴权：未配置 token 时放行，配置后必须 Bearer 匹配。"""
    if not MCP_AUTH_TOKEN:
        return
    expected = f"Bearer {MCP_AUTH_TOKEN}"
    if authorization != expected:
        raise HTTPException(status_code=401, detail="MCP 治理接口鉴权失败")


# ==================== MCP 服务注册 ====================


@router.get("/mcp/registry")
def list_mcp_registry() -> dict:
    return registry.mcp_stats()


@router.post("/mcp/registry", status_code=201)
def register_mcp(body: McpRegisterIn,
                 authorization: str | None = Header(default=None)) -> dict:
    _guard(authorization)
    return registry.register_mcp(body.model_dump())


@router.post("/mcp/registry/{server_name}/heartbeat")
def mcp_heartbeat(server_name: str, body: McpHeartbeatIn | None = None,
                  authorization: str | None = Header(default=None)) -> dict:
    _guard(authorization)
    try:
        return registry.heartbeat_mcp(server_name, body.model_dump() if body else {})
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.delete("/mcp/registry/{server_name}")
def unregister_mcp(server_name: str,
                   authorization: str | None = Header(default=None)) -> dict:
    _guard(authorization)
    return {"removed": registry.unregister_mcp(server_name)}


# ==================== Agent 集群节点 ====================


@router.get("/cluster/nodes")
def list_nodes(agentRole: str | None = None, onlyUp: bool = False) -> dict:
    nodes = registry.list_nodes(agent_role=agentRole, only_up=onlyUp)
    return {"total": len(nodes), "nodes": nodes}


@router.post("/cluster/nodes", status_code=201)
def register_node(body: NodeRegisterIn,
                  authorization: str | None = Header(default=None)) -> dict:
    _guard(authorization)
    return registry.register_node(body.model_dump())


@router.post("/cluster/nodes/{node_code}/heartbeat")
def node_heartbeat(node_code: str, body: NodeHeartbeatIn | None = None,
                   authorization: str | None = Header(default=None)) -> dict:
    _guard(authorization)
    try:
        return registry.heartbeat_node(node_code, body.model_dump() if body else {})
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.delete("/cluster/nodes/{node_code}")
def unregister_node(node_code: str,
                    authorization: str | None = Header(default=None)) -> dict:
    _guard(authorization)
    return {"removed": registry.unregister_node(node_code)}


# ==================== 路由规则 ====================


@router.get("/cluster/routes")
def list_routes() -> list[dict]:
    return registry.list_routes()


@router.post("/cluster/routes", status_code=201)
def save_route(body: RouteIn,
               authorization: str | None = Header(default=None)) -> dict:
    _guard(authorization)
    return registry.save_route(body.model_dump())


@router.delete("/cluster/routes/{route_key}")
def delete_route(route_key: str,
                 authorization: str | None = Header(default=None)) -> dict:
    _guard(authorization)
    return {"removed": registry.delete_route(route_key)}


@router.post("/cluster/dispatch")
def dispatch(body: DispatchIn) -> dict:
    try:
        return registry.dispatch(body.routeKey, body.task)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/cluster/stats")
def cluster_stats() -> dict:
    return registry.cluster_stats()