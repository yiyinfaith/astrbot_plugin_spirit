"""长文本输出自动转为 QQ 合并转发消息：一次发完，不分页、不刷屏。"""

from __future__ import annotations

import math
from typing import Any, List

try:
    from astrbot.api.message_components import Node, Nodes, Plain
except ImportError:  # pragma: no cover
    Node = Nodes = Plain = None  # type: ignore

FORWARD_PLATFORMS = {"aiocqhttp"}  # 仅 OneBot(QQ) 支持合并转发，其他平台原样发送
FORWARD_NODE_NAME = "精灵对战"
NODE_MAX_LINES = 30  # 每个转发节点最多行数，按空行分段聚合
DEFAULT_MIN_LINES = 14  # 在手机上显示达到此行数即自动合并转发
CHARS_PER_LINE = 22  # 手机端一行约能显示的汉字数，用于估算长句折行
KEEP_INLINE = "_spirit_keep_inline"  # 带此标记的结果（战斗操作面板）始终直接发送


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


def display_lines(text: str) -> int:
    """估算手机上的显示行数：汉字按 1 个字宽、英文数字按半个字宽计算折行"""
    return sum(
        max(1, math.ceil(sum(0.5 if c.isascii() else 1 for c in line) / CHARS_PER_LINE))
        for line in text.split("\n")
    )


def is_long_text(text: str, min_lines: int = DEFAULT_MIN_LINES) -> bool:
    return min_lines > 0 and display_lines(text) >= min_lines


def maybe_forward(
    event: Any,
    item: Any,
    min_lines: int = DEFAULT_MIN_LINES,
) -> Any:
    """纯文本结果超过阈值时改为合并转发；图片、@ 等混合消息与非 QQ 平台保持原样。"""
    if min_lines <= 0 or Nodes is None or getattr(item, KEEP_INLINE, False):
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
    if not is_long_text(text, min_lines):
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
