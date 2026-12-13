"""无尽塔：每层阵容由层数固定生成（全服相同），难度随层数无上限提升。"""

from __future__ import annotations

import random
from typing import TYPE_CHECKING, Dict, List

from .monster import MonsterInstance

if TYPE_CHECKING:
    from .config_manager import ConfigManager

GUARDIAN_EVERY = 10  # 每隔多少层出现一位守层者
MAX_LEVEL = 100
OVER_LEVEL_BONUS = 0.03  # 精灵满级后，每多一层属性提升的比例
TYPE_VARIETY_SKILLS = 4

# 进化链之外的高星精灵从多少级开始出现
RARE_MIN_LEVEL = {4: 20, 5: 35}

# 守层奖励，按第几个守层者循环
GUARDIAN_ITEMS = [("魔力结晶", 5), ("远古符文", 1), ("星辰之沙", 2), ("龙之精华", 1), ("传说宝箱", 1)]


def floor_level(floor: int) -> int:
    return min(MAX_LEVEL, 3 + 2 * floor)


def is_guardian(floor: int) -> bool:
    return floor % GUARDIAN_EVERY == 0


def enemy_count(floor: int) -> int:
    if is_guardian(floor):
        return 1
    return 1 if floor < 10 else 2 if floor < 25 else 3


def _candidates(config: "ConfigManager", level: int) -> List[Dict]:
    """该等级下合理出现的精灵：未到进化等级的用幼年形态，到了就用进化后的形态"""
    evolved_from: Dict[str, int] = {}
    for template in config.monsters.values():
        evo = template.get("evolution") or {}
        target = evo.get("to") or evo.get("evolves_to")
        if target:
            evolved_from[target] = evo.get("level") or evo.get("level_required") or 0
    result = []
    for mid, template in config.monsters.items():
        evo = template.get("evolution") or {}
        grown_up = evo.get("level") or evo.get("level_required") or MAX_LEVEL + 1
        minimum = evolved_from.get(mid, RARE_MIN_LEVEL.get(template.get("rarity", 3), 0))
        if minimum <= level < grown_up:
            result.append(template)
    return result or list(config.monsters.values())


def _pick_skills(monster: MonsterInstance, config: "ConfigManager") -> List[str]:
    """从该等级能学的技能里选威力最高的几个，尽量覆盖不同属性"""
    pool = [s for s in [*monster.skills, *monster.get_learnable_skills(config)] if config.get_item("skills", s)]
    pool.sort(key=lambda s: -(config.get_item("skills", s).get("power") or 0))
    chosen, types = [], set()
    for skill_id in pool:
        skill_type = config.get_item("skills", skill_id).get("type")
        if skill_type not in types:
            types.add(skill_type)
            chosen.append(skill_id)
    chosen += [s for s in pool if s not in chosen]
    return chosen[:TYPE_VARIETY_SKILLS] or monster.skills


def build_floor(config: "ConfigManager", floor: int) -> Dict:
    """返回 {"floor", "level", "weather", "guardian", "enemies"}"""
    rng = random.Random(f"spirit-tower-{floor}")
    level, guardian = floor_level(floor), is_guardian(floor)
    pool = _candidates(config, level)
    if guardian:
        top = max(t.get("rarity", 3) for t in pool)
        pool = [t for t in pool if t.get("rarity", 3) == top]
    templates = rng.sample(pool, min(enemy_count(floor), len(pool)))

    extra = max(0, floor - (MAX_LEVEL - 3) // 2) * OVER_LEVEL_BONUS
    enemies = []
    for template in templates:
        monster = MonsterInstance.from_template(
            template, level=level, config_manager=config, nature_id="hardy",
            ivs={s: 15 for s in ("hp", "attack", "defense", "sp_attack", "sp_defense", "speed")},
        )
        monster.skills = _pick_skills(monster, config)
        data = monster.to_dict()
        power = (1 + extra) * (1.1 if guardian else 1)
        data["stats"] = {k: int(v * power) for k, v in data["stats"].items()}
        data["max_hp"] = int(data["max_hp"] * (1 + extra) * (2.5 if guardian else 1))
        data["stats"]["hp"] = data["current_hp"] = data["max_hp"]
        if guardian:
            data["name"] = f"守层者·{data['name']}"
        enemies.append(data)

    weathers = [w for w in config.weathers if w != "clear"]
    weather = rng.choice(weathers) if weathers and rng.random() < 0.4 else "clear"
    return {"floor": floor, "level": level, "weather": weather, "guardian": guardian, "enemies": enemies}


def floor_reward(config: "ConfigManager", floor: int) -> Dict:
    """首次通过某层的奖励（每层只能通过一次）"""
    reward = {"coins": 100 + 15 * floor, "diamonds": 0, "items": []}
    if is_guardian(floor):
        reward["diamonds"] = 30
        item_id, amount = GUARDIAN_ITEMS[(floor // GUARDIAN_EVERY - 1) % len(GUARDIAN_ITEMS)]
        if config.get_item("items", item_id):
            reward["items"].append((item_id, amount))
    elif floor % 5 == 0:
        reward["diamonds"] = 10
    return reward


def daily_supply(config: "ConfigManager", best_floor: int) -> Dict:
    """每天按历史最高层领取的补给"""
    dust = min(20, best_floor // 3)
    return {
        "coins": min(2000, 20 * best_floor), "diamonds": 0,
        "items": [("精灵之尘", dust)] if dust and config.get_item("items", "精灵之尘") else [],
    }
