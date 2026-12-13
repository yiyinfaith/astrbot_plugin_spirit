"""精灵对战指令帮助图片渲染（与同系列钓鱼、修仙插件的帮助图风格一致）。"""

from __future__ import annotations

import math
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from typing import List, Tuple

from PIL import Image, ImageDraw, ImageFont

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
FONT_PATH = PLUGIN_ROOT / "assets" / "fonts" / "DouyinSansBold.otf"
LOGO_PATH = PLUGIN_ROOT / "logo.png"

COLOR_BG_TOP = (236, 246, 255)
COLOR_BG_BOT = (255, 255, 255)
COLOR_PRIMARY = (42, 118, 186)
COLOR_TITLE = (26, 78, 148)
COLOR_SUBTITLE = (108, 122, 137)
COLOR_CMD = (32, 39, 48)
COLOR_DESC = (102, 112, 126)
COLOR_CARD_BG = (255, 255, 255)
COLOR_CARD_BORDER = (218, 228, 240)
COLOR_CARD_SHADOW = (224, 232, 242)

WIDTH = 840
MARGIN_X = 28
COLS = 3
CARD_GAP = 12
CARD_H = 84
LOGO_SIZE = 104
HEADER_Y = 26
SECTION_TITLE_H = 38
SECTION_GAP = 22
FOOTER_H = 46

# (分组标题, [(指令, 说明)])；{prefix} 会替换为当前全局指令前缀
HELP_SECTIONS: List[Tuple[str, List[Tuple[str, str]]]] = [
    (
        "基础指令",
        [
            ("精灵注册", "成为训练师\n并选择初始伙伴"),
            ("精灵状态", "查看等级、货币\n体力、队伍与战绩"),
            ("精灵签到", "每日领取金币\n经验与体力"),
            ("精灵治疗", "消耗金币恢复\n全部精灵血量与状态"),
            ("精灵排行 [类型]", "胜场/等级/金币/钻石\n精灵/爬塔/切磋"),
            ("精灵帮助", "查看本帮助图片"),
        ],
    ),
    (
        "精灵与背包",
        [
            ("精灵背包 [精灵|物品]", "一页查看货币\n精灵与道具"),
            ("精灵详情 [序号|名称]", "不填列出全部精灵\n可填昵称/道具/技能/首领"),
            ("精灵队伍", "查看当前出战队伍"),
            ("精灵上阵 <序号>", "从背包上阵精灵\n到出战队伍"),
            ("精灵下阵 <位置>", "将精灵移回背包\n队伍至少保留 1 只"),
            ("精灵进化 [序号]", "不填序号查看\n可进化列表"),
            ("精灵学习 <序号> [技能]", "查看可学技能\n学习或替换技能"),
            ("精灵改名 <序号> <新名>", "给精灵起昵称\n最长 12 字"),
            ("精灵放生 <序号>", "放生背包中的精灵\n放生后不可恢复"),
        ],
    ),
    (
        "冒险与探索",
        [
            ("精灵区域", "查看可探索区域\n体力消耗与解锁条件"),
            ("精灵探索 [区域名]", "进入迷雾地图探索\n途中再发可重看地图"),
            ("{prefix}A1 ~ {prefix}H8", "探索中移动到\n相邻的坐标格"),
            ("精灵地图", "查看当前探索地图"),
            ("精灵战斗", "消耗体力发起\n一次快速野外战斗"),
            ("精灵退出", "战斗中退出当前战斗\n探索中结算并离开地图"),
        ],
    ),
    (
        "挑战玩法",
        [
            ("精灵爬塔 [挑战]", "不填看下一层、领补给\n填「挑战」开始战斗"),
            ("精灵切磋 <@玩家>", "与玩家轮流出手对战\n填接受/拒绝回应邀请"),
        ],
    ),
    (
        "战斗内指令",
        [
            ("精灵技能 <1~4>", "释放出战精灵\n对应序号的技能"),
            ("精灵捕捉 [精灵球名]", "不填球名查看可用球\n填球名投球捕捉"),
            ("精灵道具 [物品名]", "查看或使用\n战斗道具"),
            ("精灵切换 [序号]", "查看或切换\n出战精灵"),
        ],
    ),
    (
        "商店与物品",
        [
            ("精灵商店 [分类]", "精灵球/药水/体力/经验\n增益/材料/特殊等"),
            ("精灵购买 <物品> [数量]", "消耗金币或钻石\n购买商品"),
            ("精灵出售 <物品> [数量]", "将可出售物品\n换取金币"),
            ("精灵使用 <物品> [精灵序号]", "使用药水、糖果、装备\n材料与礼包等道具"),
        ],
    ),
]


def _gradient(width: int, height: int) -> Image.Image:
    column = Image.new("RGB", (1, height))
    span = max(1, height - 1)
    column.putdata(
        [
            tuple(int(a + (b - a) * y / span) for a, b in zip(COLOR_BG_TOP, COLOR_BG_BOT))
            for y in range(height)
        ]
    )
    return column.resize((width, height), Image.Resampling.NEAREST)


def _section_height(count: int) -> int:
    return SECTION_TITLE_H + math.ceil(count / COLS) * (CARD_H + CARD_GAP) + SECTION_GAP


def render_help_image(prefix: str = "/") -> Image.Image:
    # 字体缺失时直接抛错，由调用方降级为纯文本，避免发出一张全是方块的图
    title_font, section_font, cmd_font, subtitle_font, desc_font = (
        ImageFont.truetype(str(FONT_PATH), size) for size in (34, 22, 17, 15, 14)
    )

    sep_y = HEADER_Y + LOGO_SIZE + 14
    top_y = sep_y + 20
    height = top_y + sum(_section_height(len(cmds)) for _, cmds in HELP_SECTIONS) + FOOTER_H

    img = _gradient(WIDTH, height)
    draw = ImageDraw.Draw(img)

    with Image.open(LOGO_PATH) as src:
        logo = src.convert("RGBA").resize((LOGO_SIZE, LOGO_SIZE), Image.Resampling.LANCZOS)
    img.paste(logo, (MARGIN_X, HEADER_Y), logo)

    text_x = MARGIN_X + LOGO_SIZE + 22
    draw.text((text_x, HEADER_Y + 22), "精灵对战 · 指令帮助", fill=COLOR_TITLE, font=title_font)
    draw.text(
        (text_x, HEADER_Y + 68),
        "收服精灵、探索迷雾地图、挑战区域首领｜所有指令统一以「精灵」开头",
        fill=COLOR_SUBTITLE,
        font=subtitle_font,
    )
    draw.line([(MARGIN_X, sep_y), (WIDTH - MARGIN_X, sep_y)], fill=COLOR_CARD_BORDER, width=1)

    card_w = (WIDTH - MARGIN_X * 2 - CARD_GAP * (COLS - 1)) // COLS
    y = top_y
    for title, cmds in HELP_SECTIONS:
        draw.rounded_rectangle([MARGIN_X, y + 3, MARGIN_X + 6, y + 25], radius=3, fill=COLOR_PRIMARY)
        draw.text((MARGIN_X + 16, y), title, fill=COLOR_TITLE, font=section_font)
        for idx, (cmd, desc) in enumerate(cmds):
            x0 = MARGIN_X + idx % COLS * (card_w + CARD_GAP)
            y0 = y + SECTION_TITLE_H + idx // COLS * (CARD_H + CARD_GAP)
            x1, y1 = x0 + card_w, y0 + CARD_H
            draw.rounded_rectangle([x0 + 2, y0 + 3, x1 + 2, y1 + 3], radius=14, fill=COLOR_CARD_SHADOW)
            draw.rounded_rectangle(
                [x0, y0, x1, y1], radius=14, fill=COLOR_CARD_BG, outline=COLOR_CARD_BORDER, width=1
            )
            cx = (x0 + x1) // 2
            draw.text(
                (cx, y0 + 16), cmd.replace("{prefix}", prefix), fill=COLOR_CMD, font=cmd_font, anchor="mt"
            )
            for li, line in enumerate(desc.split("\n")):
                draw.text((cx, y0 + 43 + li * 18), line, fill=COLOR_DESC, font=desc_font, anchor="mt")
        y += _section_height(len(cmds))

    draw.text(
        (WIDTH // 2, height - 26),
        "提示：<参数> 表示必填，[参数] 表示可选｜指令别名：精灵帮助 / 精灵菜单 / 精灵指令",
        fill=COLOR_SUBTITLE,
        font=desc_font,
        anchor="mm",
    )
    return img


@lru_cache(maxsize=8)
def get_help_image_bytes(prefix: str = "/") -> bytes:
    """帮助图只随指令前缀变化，渲染一次后缓存。"""
    buf = BytesIO()
    render_help_image(prefix).save(buf, format="PNG", optimize=True)
    return buf.getvalue()
