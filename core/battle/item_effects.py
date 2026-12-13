"""药品、战斗强化剂与战斗临时数据的公共处理（战斗内外共用同一套规则）。"""

from typing import Dict, List

from .constants import STATUS_ALIASES, STATUS_NAMES_CN
from .held_items import HELD_KEY

# 战斗强化剂 battle_buff -> 生效的属性
BATTLE_BUFF_STATS: Dict[str, List[str]] = {
    "attack": ["attack", "sp_attack"],
    "defense": ["defense", "sp_defense"],
    "speed": ["speed"],
    "crit_rate": ["critical"],
    "all": ["attack", "defense", "sp_attack", "sp_defense", "speed"],
}

MEDICINE_TYPES = ("heal", "cure_status", "full_restore")

_PERSISTENT_KEYS = ("_is_in_team", "_team_position")


def strip_battle_temps(monster: Dict) -> Dict:
    """返回去掉战斗临时数据（下划线开头的增益、护盾等）的副本，用于存档。"""
    return {k: v for k, v in monster.items() if not k.startswith("_") or k in _PERSISTENT_KEYS}


def clear_field_effects(monster: Dict) -> None:
    """换下场时清除技能附加的临时效果；战斗强化剂与携带装备本场有效，予以保留。"""
    for key in [k for k in monster if k.startswith("_")]:
        if key not in _PERSISTENT_KEYS and not key.startswith(("_item_buff_", HELD_KEY)):
            del monster[key]


def _heal_amount(item: Dict, max_hp: int) -> int:
    effect = item.get("effect") or {}
    if item.get("type") == "full_restore" or effect.get("full_heal"):
        return max_hp
    if effect.get("heal_percent"):
        return max(1, int(max_hp * effect["heal_percent"] / 100))
    return int(effect.get("heal_hp") or item.get("heal_amount") or 0)


def _cures(item: Dict, status: str) -> bool:
    if not status:
        return False
    if item.get("type") in ("cure_status", "full_restore"):
        return True
    target = (item.get("effect") or {}).get("cure_status", "")
    return target == "all" or STATUS_ALIASES.get(target, target) == status


def medicine_block_reason(monster: Dict, item: Dict) -> str:
    """药品对该精灵无效时返回原因，可以使用则返回空字符串。"""
    name = monster.get("nickname") or monster.get("name", "???")
    if monster.get("current_hp", 0) <= 0:
        return f"{name} 已经倒下，需要使用复活药或「精灵治疗」"
    if _cures(item, monster.get("status")):
        return ""
    if _heal_amount(item, monster.get("max_hp", 1)) <= 0:
        return f"{name} 没有 {item.get('name', '该药品')} 能治疗的异常状态"
    if monster["current_hp"] >= monster.get("max_hp", 1):
        return f"{name} HP已满"
    return ""


def apply_medicine(monster: Dict, item: Dict) -> List[str]:
    """对精灵使用药品：恢复 HP、解除对应异常状态。"""
    reason = medicine_block_reason(monster, item)
    if reason:
        return [f"{reason}，没有效果。"]

    name = monster.get("nickname") or monster.get("name", "???")
    max_hp = monster.get("max_hp", 1)
    messages = []
    old_hp = monster["current_hp"]
    monster["current_hp"] = min(max_hp, old_hp + _heal_amount(item, max_hp))
    if monster["current_hp"] > old_hp:
        messages.append(f"{name} 恢复了 {monster['current_hp'] - old_hp} HP！")

    status = monster.get("status")
    if _cures(item, status):
        monster["status"] = None
        monster["status_turns"] = 0
        messages.append(f"{name} 的{STATUS_NAMES_CN.get(status, '异常')}状态解除了！")
    return messages
