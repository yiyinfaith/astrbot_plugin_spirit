"""养成类道具：进化石、携带装备、特训、装备位强化与性格重随（由「精灵使用」调用）。"""

import random
from typing import Awaitable, Callable, Dict, TYPE_CHECKING

from ..core.battle.constants import STAT_NAMES_CN
from ..core.battle.held_items import EQUIP_LEVEL_BONUS, MAX_EQUIP_LEVEL, describe_equip, get_equip_spec
from ..core.monster import MonsterInstance

if TYPE_CHECKING:
    from ..main import SpiritGamePlugin

TRAIN_STATS = {"生命": "hp", "HP": "hp", **{STAT_NAMES_CN[s]: s for s in (
    "attack", "defense", "sp_attack", "sp_defense", "speed"
)}}
GROWTH_EFFECTS = ("evolution_type", "equip", "train_cost", "enhance_cost", "reroll_nature")

Consume = Callable[..., Awaitable[bool]]


def is_growth_item(item: Dict) -> bool:
    effect = item.get("effect") or {}
    return any(key in effect for key in GROWTH_EFFECTS)


async def use_growth_item(
    plugin: "SpiritGamePlugin", user_id: str, item: Dict, monster_data: Dict, extra: str, consume: Consume
) -> str:
    """对指定精灵使用养成道具，返回结果文本；条件不满足时不消耗"""
    effect = item["effect"]
    config, pm = plugin.game_config, plugin.player_manager
    monster = MonsterInstance.from_dict(monster_data, config)
    name = monster.get_display_name()

    if "evolution_type" in effect:
        return await _evolve_with_stone(config, pm, monster, item, consume)
    if "equip" in effect:
        return await _toggle_equip(config, pm, user_id, monster, item, consume)

    if "train_cost" in effect:
        cost, points = int(effect["train_cost"]), int(effect.get("train_points", 20))
        stat = TRAIN_STATS.get(extra.strip().upper() if extra.isascii() else extra.strip())
        if not stat:
            return (
                f"🏋️ 每次特训消耗 {cost} 个{item['name']}，选定属性 +{points} 努力值\n"
                f"（单项上限 {monster.EV_MAX}，总上限 {monster.EV_TOTAL_MAX}，当前共 {monster.get_ev_total()}）\n"
                f"用法: 精灵使用 {item['name']} <精灵序号> <生命|攻击|防御|特攻|特防|速度>"
            )
        if monster.evs.get(stat, 0) >= monster.EV_MAX or monster.get_ev_total() >= monster.EV_TOTAL_MAX:
            return f"❌ {name} 的努力值已达到上限，道具未消耗"
        if not await consume(cost):
            return f"❌ 特训一次需要 {cost} 个{item['name']}"
        old = monster.stats[stat]
        monster.add_evs({stat: points}, config)
        await pm.update_monster(monster)
        return (
            f"🏋️ {name} 完成特训！\n{extra.strip().upper()} {old} → {monster.stats[stat]}\n"
            f"努力值: {monster.evs[stat]}/{monster.EV_MAX}（总计 {monster.get_ev_total()}/{monster.EV_TOTAL_MAX}）"
        )

    if "enhance_cost" in effect:
        if not monster.held_item:
            return f"❌ {name} 还没有携带装备，请先用「精灵使用 装备名 精灵序号」装上"
        if monster.equip_level >= MAX_EQUIP_LEVEL:
            return f"❌ {name} 的装备位已强化到最高 {MAX_EQUIP_LEVEL} 级"
        cost = int(effect["enhance_cost"]) * (monster.equip_level + 1)
        if not await consume(cost):
            return f"❌ 强化到 {monster.equip_level + 1} 级需要 {cost} 个{item['name']}"
        monster.equip_level += 1
        await pm.update_monster(monster)
        held = config.get_item("items", monster.held_item) or {}
        return (
            f"🔨 消耗 {cost} 个{item['name']}，{name} 的装备位强化到 +{monster.equip_level}（效果 +{monster.equip_level * EQUIP_LEVEL_BONUS:.0%}）\n"
            f"🛡️ {held.get('name', monster.held_item)}：{describe_equip(get_equip_spec(held), config.types, monster.equip_level)}"
        )

    # 性格重随
    choices = {k: v for k, v in config.natures.items() if k != monster.nature_id}
    if not choices:
        return "❌ 没有其他可用的性格，道具未消耗"
    if not await consume():
        return f"❌ 你没有足够的 {item['name']}"
    old = (config.get_item("natures", monster.nature_id) or {}).get("name", monster.nature_id)
    monster.nature_id = random.choices(list(choices), weights=[v.get("weight", 10) for v in choices.values()])[0]
    monster.recalculate_stats(config)
    await pm.update_monster(monster)
    nature = choices[monster.nature_id]
    return f"🌀 {name} 的性格改变了：{old} → {nature.get('name', monster.nature_id)}\n{nature.get('description', '')}".rstrip()


async def _evolve_with_stone(config, pm, monster: MonsterInstance, item: Dict, consume: Consume) -> str:
    name, effect = monster.get_display_name(), item["effect"]
    target = config.get_item("monsters", monster.evolves_to or "")
    if not target:
        return f"❌ {name} 没有后续进化，道具未消耗"
    if monster.can_evolve():
        return f"💡 {name} 已达到进化等级，直接发送「精灵进化 序号」即可，道具未消耗"
    stone_type = effect["evolution_type"]
    if stone_type != "any" and stone_type not in (*monster.types, *target.get("types", [])):
        return f"❌ {item['name']}的属性与 {name} 不符，道具未消耗"
    early = int(effect.get("early_levels", 10))
    if not monster.can_evolve(early):
        return f"❌ {name} 需要达到 Lv.{monster.evolution_level - early} 才能使用{item['name']}，道具未消耗"
    if not await consume():
        return f"❌ 你没有足够的 {item['name']}"
    monster.evolve(config, early)
    await pm.update_monster(monster)
    return (
        f"🎊 {item['name']}绽放出光芒，{name} 进化成了 {target['name']}！\n{monster.get_summary(config)}"
        "\n💡 发送「精灵学习 序号」可学习新形态的技能"
    )


async def _toggle_equip(config, pm, user_id: str, monster: MonsterInstance, item: Dict, consume: Consume) -> str:
    name, item_id = monster.get_display_name(), item["id"]
    if not await consume():
        return f"❌ 你没有足够的 {item['name']}"
    old = monster.held_item
    monster.held_item = item_id
    await pm.update_monster(monster)
    lines = [f"🛡️ {name} 携带了 {item['name']}" + (f" +{monster.equip_level}" if monster.equip_level else "")]
    lines.append(describe_equip(item["effect"]["equip"], config.types, monster.equip_level))
    if old:
        await pm.add_item(user_id, old, 1)
        lines.append(f"换下的 {(config.get_item('items', old) or {}).get('name', old)} 已放回背包")
    return "\n".join(lines)
