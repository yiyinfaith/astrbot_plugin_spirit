"""长文本输出自动转为 QQ 合并转发消息：一次发完，不分页、不刷屏。"""

from __future__ import annotations

from typing import Any, List

try:
    from astrbot.api.message_components import Node, Nodes, Plain
except ImportError:  # pragma: no cover
    Node = Nodes = Plain = None  # type: ignore

FORWARD_PLATFORMS = {"aiocqhttp"}  # 仅 OneBot(QQ) 支持合并转发，其他平台原样发送
FORWARD_NODE_NAME = "精灵对战"
NODE_MAX_LINES = 30  # 每个转发节点最多行数，按空行分段聚合
DEFAULT_MIN_LINES = 20  # 达到此行数即自动合并转发
DEFAULT_MAX_CHARS = 1200  # 行数不多但字数超过此值也视为过长


def split_segments(text: str, max_lines: int = NODE_MAX_LINES) -> List[str]:
    """按空行把文本切成段，再把相邻小段拼到同一节点，单段过长时按行硬切。"""
    blocks: List[List[str]] = []
    cur: List[str] = []
    for line in text.split("\n"):
        if line.strip():
            cur.append(line)
        elif cur:
            blocks.append(cur)
            cur = []
    if cur:
        blocks.append(cur)

    segments: List[str] = []
    buf: List[str] = []
    for block in blocks:
        while len(block) > max_lines:
            if buf:
                segments.append("\n".join(buf))
                buf = []
            segments.append("\n".join(block[:max_lines]))
            block = block[max_lines:]
        extra = len(block) + (1 if buf else 0)
        if buf and len(buf) + extra > max_lines:
            segments.append("\n".join(buf))
            buf = []
        if buf:
            buf.append("")
        buf.extend(block)
    if buf:
        segments.append("\n".join(buf))
    return segments or [text]


def is_long_text(
    text: str,
    min_lines: int = DEFAULT_MIN_LINES,
    max_chars: int = DEFAULT_MAX_CHARS,
) -> bool:
    if min_lines <= 0:
        return False
    return text.count("\n") + 1 >= min_lines or (max_chars > 0 and len(text) > max_chars)


def maybe_forward(
    event: Any,
    item: Any,
    min_lines: int = DEFAULT_MIN_LINES,
    max_chars: int = DEFAULT_MAX_CHARS,
) -> Any:
    """纯文本结果超过阈值时改为合并转发；图片、@ 等混合消息与非 QQ 平台保持原样。"""
    if min_lines <= 0 or Nodes is None:
        return item
    try:
        if event.get_platform_name() not in FORWARD_PLATFORMS:
            return item
    except Exception:
        return item
    chain = getattr(item, "chain", None)
    if not chain or not all(isinstance(c, Plain) for c in chain):
        return item
    text = "".join(c.text for c in chain).strip()
    if not is_long_text(text, min_lines, max_chars):
        return item
    try:
        uin = str(event.get_self_id() or "0")
    except Exception:
        uin = "0"
    nodes = [
        Node(uin=uin, name=FORWARD_NODE_NAME, content=[Plain(seg)])
        for seg in split_segments(text)
    ]
    return event.chain_result([Nodes(nodes)])
