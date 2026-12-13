"""精灵携带装备：读取道具 effect.equip，按装备位强化等级换算成战斗中生效的效果。"""

from typing import TYPE_CHECKING, Dict, Optional

from .constants import STAT_NAMES_CN

if TYPE_CHECKING:
    from ..config_manager import ConfigManager

MAX_EQUIP_LEVEL = 5
EQUIP_LEVEL_BONUS = 0.2  # 每级强化使效果提升的比例
HELD_KEY = "_held"

# 不随强化等级变化的参数
_FIXED_KEYS = ("revive_hp", "proc_damage")


def get_equip_spec(item: Optional[Dict]) -> Dict:
    return ((item or {}).get("effect") or {}).get("equip") or {}


def scale_spec(spec: Dict, level: int) -> Dict:
    """按强化等级放大装备效果"""
    factor = 1 + EQUIP_LEVEL_BONUS * max(0, min(MAX_EQUIP_LEVEL, int(level or 0)))
    return {
        key: {k: v * factor for k, v in value.items()} if isinstance(value, dict)
        else value if key in _FIXED_KEYS else value * factor
        for key, value in spec.items()
    }


def prepare_held_items(team: list, config: "ConfigManager") -> None:
    """战斗开始时把装备效果写入精灵的临时数据（存档时自动剔除）"""
    for monster in team:
        item = config.get_item("items", monster.get("held_item") or "")
        spec = get_equip_spec(item)
        if spec:
            monster[HELD_KEY] = {"name": item.get("name", ""), **scale_spec(spec, monster.get("equip_level", 0))}
        else:
            monster.pop(HELD_KEY, None)


def held_percent(monster: Optional[Dict], group: str, key: str = "") -> float:
    """读取装备提供的百分比效果，没有则为 0"""
    value = ((monster or {}).get(HELD_KEY) or {}).get(group, 0)
    return value.get(key, 0) if isinstance(value, dict) else value


def describe_equip(spec: Dict, types: Dict, level: int = 0) -> str:
    """装备效果的中文说明"""
    s = scale_spec(spec, level)
    parts = []
    by_value: Dict[float, list] = {}
    for stat, value in (s.get("stats") or {}).items():
        by_value.setdefault(value, []).append(STAT_NAMES_CN.get(stat, stat))
    for value, names in by_value.items():
        parts.append(f"{'、'.join(names) if len(names) < 5 else '全属性'} +{value:g}%")
    for key, text in (("type_boost", "属性技能伤害 +"), ("resist", "属性伤害承受 -")):
        for t, value in (s.get(key) or {}).items():
            parts.append(f"{types.get(t, {}).get('name', t)}{text}{value:g}%")
    if s.get("crit"):
        parts.append(f"暴击率 +{s['crit']:g}%")
    if s.get("regen"):
        parts.append(f"每回合恢复 {s['regen']:g}% HP")
    if s.get("proc_chance"):
        parts.append(f"攻击时 {s['proc_chance']:g}% 概率追加本次伤害 {s.get('proc_damage', 0):g}% 的雷击")
    if s.get("skip_chance"):
        parts.append(f"对手行动时 {s['skip_chance']:g}% 概率失败")
    if s.get("revive_chance"):
        parts.append(f"倒下时 {s['revive_chance']:g}% 概率以 {s.get('revive_hp', 0):g}% HP 复活（每场一次）")
    return "，".join(parts)
