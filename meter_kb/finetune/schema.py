"""工具规格加载与参数校验（数据工程侧，不依赖 langchain）。

工具说明书与参数签名有两个来源，按可用性自动回退：
1. 直接 import ``meter_kb.tools`` 并调用各工具工厂（langchain 可用时）；
2. AST 解析 ``meter_kb/tools.py``（本环境没有 langchain，实际走这条路径）。

两条路径产出的 ``ToolSpec`` 结构一致，因此后续的数据构造 / 质检 / 评测
不关心工具层是否可导入。
"""

from __future__ import annotations

import ast
import inspect
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
TOOLS_PATH = PROJECT_ROOT / "meter_kb" / "tools.py"

# 框架注入参数，不属于模型可见参数，不参与参数校验
_INJECTED_PARAMS = {"config"}

# 工具工厂：import 路径下逐个调用以拿到 @tool 对象
_FACTORY_NAMES = (
    "make_retrieval_tools",
    "make_protocol_tools",
    "make_calc_tools",
    "make_skill_tools",
    "make_web_tools",
)


@dataclass(frozen=True)
class ToolSpec:
    """单个工具的规格。

    name          工具名（与 TOOL_WHITELIST 一致）
    description   docstring 第一行，作为工具说明书
    params        模型可见的参数名（已剔除 config 等注入参数）
    required      必填参数；为 None 时视为 params 全部必填
    annotations   参数类型注解（"str" / "float" / "int" / ""），用于粗粒度类型校验
    """

    name: str
    description: str
    params: list[str] = field(default_factory=list)
    required: list[str] | None = None
    annotations: dict[str, str] = field(default_factory=dict)

    @property
    def required_params(self) -> list[str]:
        """必填参数列表（未显式给出时按全部参数必填处理）。"""
        if self.required is None:
            return list(self.params)
        return list(self.required)

    def as_dict(self) -> dict:
        """转成可 JSON 序列化的普通字典。"""
        return {
            "name": self.name,
            "description": self.description,
            "params": list(self.params),
            "required": self.required_params,
        }


def _annotation_name(node: ast.AST | None) -> str:
    """把 AST 注解节点转成简短类型名。"""
    if node is None:
        return ""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Constant):
        return repr(node.value)
    if isinstance(node, ast.Subscript):
        return _annotation_name(node.value)
    return ""


def _signature_from_ast(node: ast.FunctionDef) -> tuple[list[str], list[str], dict[str, str]]:
    """从函数 AST 提取（参数名, 必填参数, 类型注解）。"""
    args = node.args
    positional = list(getattr(args, "posonlyargs", [])) + list(args.args)
    defaults = list(args.defaults)
    required_positional = len(positional) - len(defaults)

    params: list[str] = []
    required: list[str] = []
    annotations: dict[str, str] = {}

    for index, arg in enumerate(positional):
        if arg.arg in _INJECTED_PARAMS:
            continue
        params.append(arg.arg)
        annotations[arg.arg] = _annotation_name(arg.annotation)
        if index < required_positional:
            required.append(arg.arg)

    for arg, default in zip(args.kwonlyargs, args.kw_defaults):
        if arg.arg in _INJECTED_PARAMS:
            continue
        params.append(arg.arg)
        annotations[arg.arg] = _annotation_name(arg.annotation)
        if default is None:
            required.append(arg.arg)

    return params, required, annotations


def _is_tool_decorated(node: ast.FunctionDef) -> bool:
    """判断函数是否带 @tool 装饰器（含 @tool(...) 形式）。"""
    for decorator in node.decorator_list:
        target = decorator.func if isinstance(decorator, ast.Call) else decorator
        if isinstance(target, ast.Name) and target.id == "tool":
            return True
        if isinstance(target, ast.Attribute) and target.attr == "tool":
            return True
    return False


def _load_via_ast() -> list[ToolSpec]:
    """AST 解析 tools.py：提取 @tool 函数名、docstring 首行与参数签名。"""
    if not TOOLS_PATH.exists():
        return []
    tree = ast.parse(TOOLS_PATH.read_text(encoding="utf-8"))
    specs: list[ToolSpec] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef) or not _is_tool_decorated(node):
            continue
        doc = ast.get_docstring(node) or ""
        first_line = doc.strip().splitlines()[0].strip() if doc.strip() else ""
        params, required, annotations = _signature_from_ast(node)
        specs.append(
            ToolSpec(
                name=node.name,
                description=first_line,
                params=params,
                required=required,
                annotations=annotations,
            )
        )
    specs.sort(key=lambda item: item.name)
    return specs


def _load_via_import() -> list[ToolSpec]:
    """import 工具层并调用工厂，拿 @tool 对象的说明书与签名（langchain 可用时）。"""
    import meter_kb.tools as tools_module  # noqa: PLC0415（延迟导入，缺失时回退 AST）

    whitelist = sorted(tools_module.TOOL_WHITELIST)
    found: dict[str, object] = {}
    for factory_name in _FACTORY_NAMES:
        factory = getattr(tools_module, factory_name, None)
        if factory is None:
            continue
        try:
            if factory_name == "make_retrieval_tools":
                mode = next(iter(tools_module.RETRIEVE_MODES))
                objects = factory(None, mode)
            else:
                objects = factory()
        except Exception:  # noqa: BLE001 - 任一工厂失败都走 AST 回退
            continue
        for obj in objects or []:
            name = getattr(obj, "name", None) or getattr(obj, "__name__", None)
            if name:
                found[name] = obj

    specs: list[ToolSpec] = []
    for name in whitelist:
        obj = found.get(name)
        if obj is None:
            raise ImportError(f"工具 {name} 未能从工厂实例化")
        doc = (getattr(obj, "__doc__", "") or "").strip()
        first_line = doc.splitlines()[0].strip() if doc else ""
        signature = inspect.signature(obj)
        params: list[str] = []
        required: list[str] = []
        annotations: dict[str, str] = {}
        for param in signature.parameters.values():
            if param.name in _INJECTED_PARAMS or param.kind in (
                inspect.Parameter.VAR_POSITIONAL,
                inspect.Parameter.VAR_KEYWORD,
            ):
                continue
            params.append(param.name)
            annotation = param.annotation
            annotations[param.name] = (
                annotation.__name__ if isinstance(annotation, type) else str(annotation)
            )
            if param.default is inspect.Parameter.empty:
                required.append(param.name)
        specs.append(
            ToolSpec(
                name=name,
                description=first_line,
                params=params,
                required=required,
                annotations=annotations,
            )
        )
    return specs


@lru_cache(maxsize=1)
def _cached_specs() -> tuple[ToolSpec, ...]:
    """加载并缓存工具规格（import 优先，失败回退 AST）。"""
    try:
        specs = _load_via_import()
        if len(specs) < 12:
            raise ImportError(f"import 路径只拿到 {len(specs)} 个工具，回退 AST")
        return tuple(specs)
    except Exception:  # noqa: BLE001 - 无 langchain 时必然走这里
        return tuple(_load_via_ast())


def load_tool_specs() -> list[ToolSpec]:
    """返回全部工具规格（按名称排序），至少覆盖 TOOL_WHITELIST 的 12 个工具。"""
    return list(_cached_specs())


def get_tool_spec(name: str) -> ToolSpec | None:
    """按名称查工具规格，不存在返回 None。"""
    for spec in load_tool_specs():
        if spec.name == name:
            return spec
    return None


def validate_args(spec: ToolSpec, args: dict) -> tuple[bool, str]:
    """校验一次工具调用的参数。

    规则：多余参数 / 缺少必填参数 / 空字符串或 null / 数字参数非数字 /
    字符串参数类型不符 → (False, 原因)，否则 (True, "")。
    """
    if args is None:
        args = {}
    if not isinstance(args, dict):
        return False, "参数必须是 JSON 对象"

    extra = sorted(key for key in args if key not in spec.params)
    if extra:
        return False, f"多余参数：{'、'.join(extra)}"

    missing = [name for name in spec.required_params if name not in args]
    if missing:
        return False, f"缺少必填参数：{'、'.join(missing)}"

    for key, value in args.items():
        if value is None:
            return False, f"参数 {key} 不能为 null"
        if isinstance(value, str) and not value.strip():
            return False, f"参数 {key} 不能为空"
        annotation = spec.annotations.get(key, "")
        if annotation in ("float", "int"):
            try:
                float(value)
            except (TypeError, ValueError):
                return False, f"参数 {key} 必须是数字"
        elif annotation == "str" and not isinstance(value, str):
            return False, f"参数 {key} 类型应为字符串"
    return True, ""
