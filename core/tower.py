"""无尽塔与历练场规则：每层的等级与首领、野外出现的精灵、胜利后的宝箱与事件。

每 10 层由一位首领把守，首领按等级从低到高排列；其余层随机出现该等级的野生精灵，可以捕捉。
全部首领打完后从头轮换，对手等级继续升高，满级后属性逐层增强，没有尽头。
"""

from __future__ import annotations

import random
from typing import TYPE_CHECKING, Dict, List, Optional, Tuple

if TYPE_CHECKING:
    from .config_manager import ConfigManager

BOSS_EVERY = 10        # 每隔多少层出现一位首领
START_LEVEL = 2        # 第 1 层从这个等级往上涨
EARLY_CURVE = 1.4
MAX_LEVEL = 100
LEVEL_PER_FLOOR = 2    # 首领轮换一遍之后，每层提升的等级
POWER_PER_FLOOR = 0.005  # 满级之后，每层提升的属性比例
REWARD_MULTIPLIER = 4  # 塔内普通层的精灵经验、金币、训练师经验是基础值的几倍
BOSS_STAMINA = 2       # 首领层的体力消耗倍数

# 精灵从多少级开始出现在野外：能进化的幼年形态较早，单独成型的按稀有度
BASE_FORM_LEVEL = {4: 12, 5: 25}
FINAL_FORM_LEVEL = {3: 10, 4: 20, 5: 35}
OUTGROWN_LEVELS = 15  # 幼年形态在超过进化等级这么多级之后不再出现
RARITY_WEIGHTS = {1: 30, 2: 30, 3: 24, 4: 12, 5: 4}

# 首领轮换一遍之后，每个首领层的首通道具（循环）
LATER_BOSS_ITEMS = [("魔力结晶", 5), ("远古符文", 1), ("星辰之沙", 2), ("龙之精华", 1), ("传说宝箱", 1)]

COMMON_LOOT = ("治疗药水", "精灵球", "解毒剂", "精灵之尘")
RARE_LOOT = (("远古符文", 0.35), ("钻石礼包小", 0.2), ("幸运四叶草", 0.05))

# 历练场（精灵历练）：经验比爬塔多、金币比爬塔少、没有宝箱，另外掉落养成材料
TRAINING_EXP = 6
TRAINING_COINS = 2
TRAINING_LOOT = (("精灵之尘", 0.35, 2), ("魔力结晶", 0.05, 1))  # (道具, 概率, 最多几个)

BLESSING = {"percent": 20, "turns": 5}
HEAL_PERCENT = 30
TRAP_PERCENT = 15


# ==================== 楼层 ====================

def is_boss_floor(floor: int) -> bool:
    return floor % BOSS_EVERY == 0


def boss_order(config: "ConfigManager") -> List[Tuple[str, Dict]]:
    """首领出场顺序：按等级从低到高"""
    return sorted(config.bosses.items(), key=lambda x: x[1].get("level", 1))


def boss_floor(config: "ConfigManager", boss_id: str) -> int:
    """首领第一次出现在第几层"""
    return ([bid for bid, _ in boss_order(config)].index(boss_id) + 1) * BOSS_EVERY


def _strength(boss: Dict) -> int:
    return sum((boss.get("base_stats") or {}).values())


def floor_info(config: "ConfigManager", floor: int) -> Dict:
    """返回 {"floor", "level", "power", "boss_id", "boss", "first_round"}；非首领层 boss_id 为空"""
    order = boss_order(config)
    index, step = (floor - 1) // BOSS_EVERY, (floor - 1) % BOSS_EVERY + 1
    power = 1.0
    if index < len(order):
        low = order[index - 1][1].get("level", 1) if index else START_LEVEL
        high = order[index][1].get("level", 1)
        # 最开始的几层涨得慢一些，给只有一只初始精灵的新手留出练级空间
        progress = (step / BOSS_EVERY) ** (1 if index else EARLY_CURVE)
        level = round(low + (high - low) * progress)
    else:
        last = order[-1][1].get("level", 1) if order else START_LEVEL
        raw = last + LEVEL_PER_FLOOR * (floor - len(order) * BOSS_EVERY)
        level = min(MAX_LEVEL, raw)
        power += max(0, raw - MAX_LEVEL) / LEVEL_PER_FLOOR * POWER_PER_FLOOR

    info = {"floor": floor, "level": max(1, level), "power": power, "boss_id": "", "boss": None,
            "first_round": index < len(order)}
    if order and is_boss_floor(floor):
        info["boss_id"], info["boss"] = order[index % len(order)]
        if not info["first_round"]:
            # 再次登场时，基础属性偏低的首领补足到平均水平，不会比前面的层更弱
            average = sum(_strength(b) for _, b in order) / len(order)
            info["power"] *= max(1, average / (_strength(info["boss"]) or average or 1))
    return info


def roll_weather(config: "ConfigManager") -> str:
    """多数时候晴朗，其余随机一种天气"""
    others = [w for w in config.weathers if w != "clear"]
    return random.choice(others) if others and random.random() < 0.35 else "clear"


# ==================== 野外精灵 ====================

def _evolution(template: Dict) -> Tuple[str, int]:
    evo = template.get("evolution") or {}
    return evo.get("to") or evo.get("evolves_to") or "", evo.get("level") or evo.get("level_required") or 0


def wild_range(config: "ConfigManager", monster_id: str) -> Optional[Tuple[int, int]]:
    """精灵在野外出现的等级范围；不会在野外出现时返回 None"""
    template = config.monsters[monster_id]
    if template.get("wild_weight") == 0:
        return None
    rarity = template.get("rarity", 3)
    target, grown = _evolution(template)
    low = template.get("wild_level") or max(
        (_evolution(t)[1] for t in config.monsters.values() if _evolution(t)[0] == monster_id),
        default=(BASE_FORM_LEVEL if target else FINAL_FORM_LEVEL).get(rarity, 1),
    )
    return low, max(low, grown + OUTGROWN_LEVELS) if target and grown else MAX_LEVEL


def wild_pool(config: "ConfigManager", level: int, rare_bonus: float = 1.0, type_id: str = "") -> Dict[str, float]:
    """某等级下可能遇到的精灵及权重，越稀有越少见；指定属性但没有合适的精灵时返回空"""
    pool = {}
    for mid, template in config.monsters.items():
        if type_id and type_id not in template.get("types", []):
            continue
        span = wild_range(config, mid)
        if span and span[0] <= level <= span[1]:
            rarity = template.get("rarity", 3)
            weight = template.get("wild_weight") or RARITY_WEIGHTS.get(rarity, 24)
            pool[mid] = weight * (rare_bonus if rarity >= 4 else 1)
    return pool if pool or type_id else {mid: 1 for mid in config.monsters}


def roll_wild(config: "ConfigManager", level: int, rare_bonus: float = 1.0, type_id: str = "") -> Dict:
    """随机抽取一只野生精灵的模板"""
    pool = wild_pool(config, level, rare_bonus, type_id)
    return config.monsters[random.choices(list(pool), list(pool.values()))[0]]


def strengthen(monster: Dict, power: float) -> None:
    """按倍率提升一只精灵的全部属性并回满血"""
    if power == 1:
        return
    monster["stats"] = {k: int(v * power) for k, v in monster["stats"].items()}
    monster["max_hp"] = monster["current_hp"] = int(monster["max_hp"] * power)


# ==================== 历练场 ====================

def training_levels(config: "ConfigManager", team: List[Dict], type_id: str = "") -> List[int]:
    """历练场对手的可能等级：与队伍平均等级相近，低等级时不会更强；指定属性时只留能遇到的等级"""
    levels = [m.get("level", 1) for m in team if m.get("current_hp", 0) > 0] or [m.get("level", 1) for m in team]
    average = sum(levels) // max(1, len(levels))
    span = range(max(1, average - 3), min(MAX_LEVEL, average + (0 if average < 15 else 3)) + 1)
    return [lv for lv in span if not type_id or wild_pool(config, lv, type_id=type_id)]


def type_levels(config: "ConfigManager", type_id: str) -> Optional[Tuple[int, int]]:
    """某属性的精灵在野外出现的等级范围"""
    spans = [wild_range(config, mid) for mid, t in config.monsters.items() if type_id in t.get("types", [])]
    spans = [s for s in spans if s]
    return (min(s[0] for s in spans), max(s[1] for s in spans)) if spans else None


def roll_training_loot(config: "ConfigManager") -> List[Tuple[str, int]]:
    """历练场胜利后的养成材料"""
    return [(item_id, random.randint(1, most)) for item_id, chance, most in TRAINING_LOOT
            if config.get_item("items", item_id) and random.random() < chance]


# ==================== 奖励 ====================

def first_clear_reward(config: "ConfigManager", floor: int) -> Dict:
    """首次通过某层的额外奖励（首领本身的首通奖励另算）"""
    reward = {"coins": 50 + 10 * floor, "diamonds": 0, "items": []}
    later = floor // BOSS_EVERY - len(config.bosses)
    if is_boss_floor(floor) and later > 0:
        reward["diamonds"] = 50
        item_id, amount = LATER_BOSS_ITEMS[(later - 1) % len(LATER_BOSS_ITEMS)]
        if config.get_item("items", item_id):
            reward["items"].append((item_id, amount))
    elif not is_boss_floor(floor) and floor % 5 == 0:
        reward["diamonds"] = 10
    return reward


def roll_event(
    treasure_rate: float, rare_treasure_rate: float, event_rate: float
) -> str:
    """胜利后遇到什么：rare_chest / chest / heal / blessing / trap，或空字符串"""
    roll = random.random() * 100
    if roll < rare_treasure_rate:
        return "rare_chest"
    if roll < rare_treasure_rate + treasure_rate:
        return "chest"
    if roll < rare_treasure_rate + treasure_rate + event_rate:
        return random.choices(("heal", "blessing", "trap"), (45, 25, 30))[0]
    return ""


def open_chest(config: "ConfigManager", level: int, rare: bool) -> Dict:
    """宝箱内容，金币随楼层等级提高"""
    if rare:
        reward = {"coins": random.randint(200, 400) + 10 * level, "diamonds": random.randint(5, 10), "items": []}
        loot = [(item_id, 1) for item_id, chance in RARE_LOOT if random.random() < chance]
    else:
        reward = {"coins": random.randint(40, 120) + 4 * level, "diamonds": 0, "items": []}
        loot = [(random.choice(COMMON_LOOT), random.randint(1, 3))] if random.random() < 0.5 else []
    reward["items"] = [x for x in loot if config.get_item("items", x[0])]
    return reward
