"""多 Agent 协作子包（项目B）。"""

from .core import AGENT_ROLES, GRAPH_SCHEMA, build_graph, new_run_state, set_event_sink

__all__ = ["build_graph", "new_run_state", "set_event_sink", "GRAPH_SCHEMA", "AGENT_ROLES"]
