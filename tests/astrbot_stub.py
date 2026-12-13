"""最小 AstrBot 测试桩：脱离完整 AstrBot 进程运行精灵世界插件单元测试。"""

from __future__ import annotations

import asyncio
import importlib
import inspect
import logging
import sys
import types
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional


class GreedyStr(str):
    """与框架一致：接收其余全部文本"""


class FakePlain:
    def __init__(self, text: str):
        self.text = str(text)

    def __str__(self) -> str:
        return self.text


class FakeAt:
    def __init__(self, qq: Any, name: str = ""):
        self.qq = qq
        self.name = name


class FakeNode:
    def __init__(self, content: List[Any], uin: str = "0", name: str = ""):
        self.content = list(content)
        self.uin = uin
        self.name = name


class FakeNodes:
    def __init__(self, nodes: List[Any]):
        self.nodes = list(nodes)


class FakePlainResult(str):
    """兼容字符串断言与 maybe_forward 的 .chain 属性"""

    def __new__(cls, text: str):
        obj = super().__new__(cls, text)
        obj.chain = [FakePlain(text)]
        return obj


class FakeImage:
    def __init__(self, data: bytes):
        self.data = data

    @classmethod
    def fromBytes(cls, data: bytes) -> "FakeImage":
        return cls(data)


class FakeEvent:
    def __init__(
        self,
        sender_id: str,
        message_str: str = "",
        sender_name: str = "测试玩家",
        group_id: str = "",
        umo: str = "test:group:1001",
        is_wake: bool = False,
        consumed_prefix: str = "",
        platform_name: str = "test",
        self_id: str = "999999",
        mentions: tuple = (),
    ):
        self._messages = [FakeAt(uid) for uid in mentions]
        self._sender_id = str(sender_id)
        self.message_str = message_str
        self._sender_name = sender_name
        self._group_id = str(group_id)
        self.unified_msg_origin = umo
        self._platform_name = platform_name
        self._self_id = str(self_id)
        self.is_wake = is_wake
        self.is_at_or_wake_command = is_wake
        self._extras: Dict[str, Any] = {}
        if consumed_prefix:
            self._extras["_consumed_wake_prefix"] = consumed_prefix
        self.stopped = False
        self.sent: List[Any] = []

    def get_extra(self, key: str, default: Any = None) -> Any:
        return self._extras.get(key, default)

    def get_sender_id(self) -> str:
        return self._sender_id

    def get_sender_name(self) -> str:
        return self._sender_name

    def get_group_id(self) -> str:
        return self._group_id

    def get_self_id(self) -> str:
        return self._self_id

    def get_messages(self) -> List[Any]:
        return self._messages

    def get_platform_name(self) -> str:
        return self._platform_name

    def plain_result(self, text: str) -> str:
        return FakePlainResult(text)

    def chain_result(self, chain: List[Any]) -> List[Any]:
        return chain

    def stop_event(self) -> None:
        self.stopped = True

    async def send(self, msg: Any) -> None:
        self.sent.append(msg)


class FakeContext:
    def __init__(self, wake_prefix: Optional[List[str]] = None):
        self.registered_web_apis: List[tuple] = []
        self._config = {"wake_prefix": wake_prefix if wake_prefix is not None else ["/"]}

    def get_config(self, umo: Any = None) -> Dict[str, Any]:
        return dict(self._config)

    def register_web_api(self, route: str, view_handler: Callable, methods: List[str], desc: str = ""):
        self.registered_web_apis.append((route, view_handler, list(methods), desc))


class FakeRequest:
    def __init__(self, query: Optional[Dict[str, Any]] = None, body: Any = None):
        self.query = query or {}
        self._body = {} if body is None else body

    async def json(self, default: Any = None) -> Any:
        return self._body if self._body is not None else default


# 等待玩家回复的会话；插件模块只导入一次，所以放在模块级共用
SESSIONS: Dict[str, Any] = {}
SESSION_TIMEOUT = 0.3


async def dispatch(event) -> bool:
    """把消息交给等待中的会话（同真实框架：按各会话的过滤器计算标识）"""
    for session_filter, *_ in list(SESSIONS.values()):
        target = SESSIONS.get(session_filter.filter(event))
        if target:
            await target[1](target[2], event)
            return True
    return False


def install_astrbot_stub(data_root: Path) -> None:
    astrbot = types.ModuleType("astrbot")
    api = types.ModuleType("astrbot.api")
    event_mod = types.ModuleType("astrbot.api.event")
    star_mod = types.ModuleType("astrbot.api.star")
    web_mod = types.ModuleType("astrbot.api.web")
    comp_mod = types.ModuleType("astrbot.api.message_components")
    core_mod = types.ModuleType("astrbot.core")
    core_star_mod = types.ModuleType("astrbot.core.star")
    core_filter_mod = types.ModuleType("astrbot.core.star.filter")
    core_cmd_mod = types.ModuleType("astrbot.core.star.filter.command")
    core_cmd_mod.GreedyStr = GreedyStr
    core_emt_mod = types.ModuleType("astrbot.core.star.filter.event_message_type")
    core_utils_mod = types.ModuleType("astrbot.core.utils")
    core_sw_mod = types.ModuleType("astrbot.core.utils.session_waiter")

    api.logger = logging.getLogger("astrbot_spirit_test")
    api.AstrBotConfig = dict

    class _Filter:
        @staticmethod
        def command(name: str, alias: Any = None):
            def decorator(fn):
                fn._cmd_name = name
                fn._cmd_alias = set(alias) if alias else set()
                return fn
            return decorator

        @staticmethod
        def command_group(name: str):
            raise AssertionError(f"不允许使用 command_group({name})")

        @staticmethod
        def regex(pattern: str):
            def decorator(fn):
                fn._regex_pattern = pattern
                return fn
            return decorator

        @staticmethod
        def event_message_type(msg_type: Any, priority: int = 0):
            def decorator(fn):
                fn._event_message_type = msg_type
                fn._priority = priority
                return fn
            return decorator

    event_mod.AstrMessageEvent = FakeEvent
    event_mod.MessageChain = list
    event_mod.filter = _Filter

    class _Star:
        def __init__(self, context: Any):
            self.context = context

    class _StarTools:
        @staticmethod
        def get_data_dir(plugin_name: str = "astrbot_plugin_spirit") -> Path:
            p = Path(data_root) / plugin_name
            p.mkdir(parents=True, exist_ok=True)
            return p

    star_mod.Context = FakeContext
    star_mod.Star = _Star
    star_mod.StarTools = _StarTools
    core_star_mod.StarTools = _StarTools

    class _EventMessageType:
        ALL = "ALL"

    core_emt_mod.EventMessageType = _EventMessageType

    class _SessionFilter:
        def filter(self, event: Any) -> str:
            return event.unified_msg_origin

    class _SessionController:
        def __init__(self):
            self.done = asyncio.Event()

        def keep(self, **kwargs):
            pass

        def stop(self):
            self.done.set()

    def _session_waiter(**kwargs):
        def decorator(fn):
            async def wrapper(event, session_filter=None):
                key, controller = session_filter.filter(event), _SessionController()
                entry = SESSIONS[key] = (session_filter, fn, controller)
                try:
                    await asyncio.wait_for(controller.done.wait(), SESSION_TIMEOUT)
                finally:
                    if SESSIONS.get(key) is entry:
                        del SESSIONS[key]
            return wrapper
        return decorator

    core_sw_mod.session_waiter = _session_waiter
    core_sw_mod.SessionController = _SessionController
    core_sw_mod.SessionFilter = _SessionFilter

    web_mod.request = FakeRequest()
    web_mod.json_response = lambda data, status_code=200: {"status": status_code, "data": data}
    web_mod.error_response = lambda msg, status_code=400: {"status": status_code, "error": msg}

    comp_mod.Image = FakeImage
    comp_mod.Plain = FakePlain
    comp_mod.Node = FakeNode
    comp_mod.At = FakeAt
    comp_mod.Nodes = FakeNodes

    for name, mod in [
        ("astrbot", astrbot),
        ("astrbot.api", api),
        ("astrbot.api.event", event_mod),
        ("astrbot.api.star", star_mod),
        ("astrbot.api.web", web_mod),
        ("astrbot.api.message_components", comp_mod),
        ("astrbot.core", core_mod),
        ("astrbot.core.star", core_star_mod),
        ("astrbot.core.star.filter", core_filter_mod),
        ("astrbot.core.star.filter.command", core_cmd_mod),
        ("astrbot.core.star.filter.event_message_type", core_emt_mod),
        ("astrbot.core.utils", core_utils_mod),
        ("astrbot.core.utils.session_waiter", core_sw_mod),
    ]:
        sys.modules[name] = mod


def load_plugin(tmp_dir: Path, config: Optional[Dict[str, Any]] = None):
    install_astrbot_stub(tmp_dir)
    plugin_root = Path(__file__).resolve().parent.parent
    parent = str(plugin_root.parent)
    if parent not in sys.path:
        sys.path.insert(0, parent)
    pkg_name = plugin_root.name
    main_mod = importlib.import_module(f"{pkg_name}.main")
    # 模块只导入一次，每次加载都要指向本次的数据目录
    main_mod.StarTools = sys.modules["astrbot.api.star"].StarTools
    ctx = FakeContext()
    plugin = main_mod.SpiritGamePlugin(ctx, config or {})
    return plugin, ctx


async def run_cmd(gen) -> List[Any]:
    out: List[Any] = []
    async for item in gen:
        out.append(item)
    return out


async def send_text(plugin, event, message: str) -> List[Any]:
    """像真实框架那样按「指令 参数…」解析并执行（规则同 CommandFilter.validate_and_convert_params）"""
    command, *params = message.split()
    handler = next(
        fn for fn in vars(type(plugin)).values()
        if command == getattr(fn, "_cmd_name", None) or command in getattr(fn, "_cmd_alias", ())
    )
    kwargs: Dict[str, Any] = {}
    for i, (name, p) in enumerate(list(inspect.signature(handler, eval_str=True).parameters.items())[2:]):
        spec = p.annotation if p.default is inspect.Parameter.empty else p.default
        if spec is GreedyStr:
            kwargs[name] = " ".join(params[i:])
            break
        if i >= len(params):
            if isinstance(spec, type):
                raise ValueError(f"缺少参数 {name}")
            kwargs[name] = spec
        elif isinstance(spec, type):
            kwargs[name] = spec(params[i])
        else:
            kwargs[name] = type(spec)(params[i])
    return await run_cmd(handler(plugin, event, **kwargs))
