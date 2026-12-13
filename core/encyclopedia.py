"""「精灵详情」的全部输出：精灵（含玩家自己的个体）、道具、技能与首领资料。"""

from __future__ import annotations

from typing import TYPE_CHECKING, Dict, List, Optional, Tuple

from . import tower
from .battle.constants import STAT_NAMES_CN, STAT_STAGE_MAX, STATUS_ALIASES, STATUS_NAMES_CN
from .battle.held_items import describe_equip, get_equip_spec
from .formulas import GameFormulas
from .monster import MonsterInstance

if TYPE_CHECKING:
    from .config_manager import ConfigManager

LINE = "━━━━━━━━━━━━━━━━━━━━"
KINDS = (("monsters", "精灵"), ("items", "道具"), ("skills", "技能"), ("bosses", "首领"))
MAX_CANDIDATES = 12

OBTAIN_NAMES = {"rare_treasure": "无尽塔的稀有宝箱"}

CATEGORY_NAMES = {"physical": "物理", "special": "特殊", "status": "变化"}


def _evolution_target(monster: Dict) -> Tuple[str, int]:
    evo = monster.get("evolution") or {}
    return evo.get("to") or evo.get("evolves_to") or "", evo.get("level") or evo.get("level_required") or 0


class Encyclopedia:
    def __init__(self, config: "ConfigManager"):
        self.config = config

    # ---------- 查找 ----------

    def search(self, name: str) -> Tuple[List[Tuple[str, str, Dict]], bool]:
        """返回 ([(类别, 类别名, 资料)], 是否完全一致)；没有完全一致的名称时按包含关系匹配。"""
        key = name.strip().lower()
        exact, partial = [], []
        for kind, label in KINDS:
            for item_id, data in self.config.get(kind).items():
                names = {str(item_id).lower(), str(data.get("name", item_id)).lower()}
                if key in names:
                    exact.append((kind, label, data))
                elif any(key in n for n in names):
                    partial.append((kind, label, data))
        return (exact, True) if exact else (partial, False)

    def describe(self, name: str, inventory: Dict[str, int], monsters: Optional[List[Dict]] = None) -> str:
        """名称唯一（或同名）时展示资料，有多个相近名称时列出候选；monsters 为玩家自己的精灵。"""
        monsters = monsters or []
        key = name.strip().lower()
        nicknames = [(m.get("nickname") or "").lower() for m in monsters]
        # 昵称与自己的精灵一致时直接展示该精灵
        own = self._prefer(monsters, [i for i, n in enumerate(nicknames) if n == key])
        if own is not None:
            return self.describe_own(monsters, own)

        found, is_exact = self.search(name)
        similar = [] if is_exact else [i for i, n in enumerate(nicknames) if key in n]
        if not found and len(similar) == 1:
            return self.describe_own(monsters, similar[0])
        if not found and not similar:
            return (
                f"❌ 没有找到「{name}」\n"
                "可以填背包序号、精灵昵称，或精灵、道具、技能、首领的名称"
            )
        if len(found) + len(similar) > 1 and not is_exact:
            options = [f"• {monsters[i]['nickname']}（我的精灵，序号 {i + 1}）" for i in similar]
            options += [f"• {d.get('name', '???')}（{label}）" for _, label, d in found]
            lines = [f"🔎 找到 {len(options)} 个包含「{name}」的结果：", LINE, *options[:MAX_CANDIDATES]]
            if len(options) > MAX_CANDIDATES:
                lines.append(f"… 还有 {len(options) - MAX_CANDIDATES} 个，请输入更完整的名称")
            lines += [LINE, "💡 发送「精灵详情 完整名称」查看"]
            return "\n".join(lines)

        renderers = {
            "monsters": lambda d: self._monster(d, monsters, self._pick_own(d, monsters)),
            "items": lambda d: self._item(d, inventory),
            "skills": self._skill,
            "bosses": self._boss,
        }
        return "\n\n".join("\n".join(renderers[kind](data)) for kind, _, data in found)

    def describe_own(self, monsters: List[Dict], index: int) -> str:
        """按背包位置（从 0 开始）展示自己的精灵，内容与按名称查询完全一致。"""
        data = monsters[index]
        template = self.config.get_item("monsters", data.get("template_id", "")) or {
            "id": data.get("template_id"), "name": data.get("name"), "rarity": data.get("rarity", 3),
            "types": data.get("types", []), "description": data.get("description", ""),
            "base_stats": data.get("base_stats", {}),
        }
        return "\n".join(self._monster(template, monsters, index))

    @staticmethod
    def _prefer(monsters: List[Dict], indexes: List[int]) -> Optional[int]:
        """有多只符合时，优先展示出战中、等级更高的一只"""
        return max(
            indexes, key=lambda i: (bool(monsters[i].get("_is_in_team")), monsters[i].get("level", 1)), default=None
        )

    def _pick_own(self, template: Dict, monsters: List[Dict]) -> Optional[int]:
        return self._prefer(
            monsters, [i for i, m in enumerate(monsters) if m.get("template_id") == template.get("id")]
        )

    # ---------- 公共片段 ----------

    def _name(self, kind: str, item_id: str) -> str:
        return (self.config.get_item(kind, item_id) or {}).get("name", item_id)

    def _types(self, types: List[str]) -> str:
        chart = self.config.types
        if types == ["normal"]:
            return "普通"
        return " ".join(f"{chart.get(t, {}).get('icon', '')}{chart.get(t, {}).get('name', t)}" for t in types)

    def _matchups(self, types: List[str]) -> str:
        """受到各属性攻击时的克制关系"""
        chart = self.config.types
        weak, resist = [], []
        for attack_type, data in chart.items():
            rate = GameFormulas.get_type_effectiveness(attack_type, types, chart)
            if rate != 1:
                (weak if rate > 1 else resist).append(f"{data.get('name', attack_type)}×{rate:g}")
        parts = []
        if weak:
            parts.append("弱点 " + "、".join(weak))
        if resist:
            parts.append("抵抗 " + "、".join(resist))
        return "；".join(parts) or "无特殊克制"

    @staticmethod
    def _stats(stats: Dict) -> List[str]:
        return [
            f"HP {stats.get('hp', 0)} | 攻击 {stats.get('attack', 0)} | 防御 {stats.get('defense', 0)}",
            f"特攻 {stats.get('sp_attack', 0)} | 特防 {stats.get('sp_defense', 0)} | 速度 {stats.get('speed', 0)}",
        ]

    # ---------- 各类资料 ----------

    def _own_monster(self, monsters: List[Dict], index: int) -> List[str]:
        """玩家自己这只精灵的实际数据"""
        m = MonsterInstance.from_dict(monsters[index], self.config)
        nature = self.config.get_item("natures", m.nature_id) or {}
        iv_total, iv_rating = GameFormulas.get_iv_rating(m.ivs)
        status = f" {STATUS_NAMES_CN.get(m.status, m.status)}" if m.status else ""
        nickname = f"「{m.nickname}」" if m.nickname else ""
        lines = [
            "",
            f"【我的精灵】{nickname}序号 {index + 1} | Lv.{m.level}"
            + (" | 出战中" if monsters[index].get("_is_in_team") else ""),
            f"HP {m.get_hp_bar()} {m.current_hp}/{m.max_hp}{status}",
            f"攻击 {m.stats.get('attack', 0)} | 防御 {m.stats.get('defense', 0)} | 速度 {m.stats.get('speed', 0)}",
            f"特攻 {m.stats.get('sp_attack', 0)} | 特防 {m.stats.get('sp_defense', 0)}",
            f"性格：{nature.get('name', m.nature_id)}" + (f"（{nature['description']}）" if nature.get("description") else ""),
            f"个体值：{iv_total}/186 [{iv_rating}] | 努力值：{m.get_ev_total()}/{m.EV_TOTAL_MAX}",
            "经验：已满级" if m.level >= 100 else f"经验：{m.exp}/{GameFormulas.calculate_exp_required(m.level)}",
        ]
        held = self.config.get_item("items", m.held_item or "")
        if held:
            effect = describe_equip(get_equip_spec(held), self.config.types, m.equip_level)
            lines.append(f"装备：{held.get('name')} +{m.equip_level}（{effect}）")
        else:
            lines.append("装备：无" + (f"（装备位 +{m.equip_level}）" if m.equip_level else ""))
        lines.append("技能：")
        for i, skill_id in enumerate(m.skills, 1):
            skill = self.config.get_item("skills", skill_id) or {"name": skill_id}
            power = f"威力 {skill['power']}" if skill.get("power") else "辅助"
            lines.append(f"  {i}. {skill.get('name', skill_id)} {self._types([skill.get('type', 'normal')])} {power}")
        if m.get_learnable_skills(self.config):
            lines.append(f"💡 有可学习的技能，发送「精灵学习 {index + 1}」查看")
        others = [
            str(i + 1) for i, x in enumerate(monsters)
            if i != index and x.get("template_id") == monsters[index].get("template_id")
        ]
        if others:
            lines.append(f"💡 还有同种精灵，序号 {'、'.join(others[:10])}")
        same_name = [
            str(i + 1) for i, x in enumerate(monsters)
            if i != index and m.nickname and x.get("nickname") == m.nickname and str(i + 1) not in others
        ]
        if same_name:
            lines.append(f"💡 还有同昵称的精灵，序号 {'、'.join(same_name[:10])}")
        return lines

    def _monster(self, d: Dict, monsters: List[Dict], own_index: Optional[int]) -> List[str]:
        """精灵资料：自己拥有时附上实际数据，按序号与按名称查询共用"""
        stats = d.get("base_stats") or {}
        lines = [] if own_index is not None else [f"❌ 你还没有「{d.get('name')}」，以下是图鉴资料", ""]
        lines += [
            f"📖 {d.get('name')} {'⭐' * d.get('rarity', 3)}",
            LINE,
            d.get("description", ""),
            f"属性：{self._types(d.get('types', []))}",
            f"受击：{self._matchups(d.get('types', []))}",
            *(self._own_monster(monsters, own_index) if own_index is not None else []),
            "",
            "【图鉴资料】",
            f"种族值（合计 {sum(stats.values())}）：",
            *self._stats(stats),
            "初始技能：" + "、".join(self._name("skills", s) for s in d.get("skills", [])),
        ]
        learnable = d.get("learnable_skills") or {}
        if learnable:
            learned = sorted(learnable.items(), key=lambda x: int(x[0]))
            lines.append("升级习得：" + "、".join(f"Lv.{lv} {self._name('skills', s)}" for lv, s in learned))

        target, level = _evolution_target(d)
        if target:
            lines.append(f"进化：Lv.{level or '?'} → {self._name('monsters', target)}")
        sources = [
            m.get("name", mid) for mid, m in self.config.monsters.items() if _evolution_target(m)[0] == d.get("id")
        ]
        if sources:
            lines.append("由 " + "、".join(sources) + " 进化而来")

        lines.append(f"野外出没：{self._habitat(d.get('id'))}")
        return lines

    def _habitat(self, monster_id: str) -> str:
        """出现的等级范围与对应的塔层"""
        span = tower.wild_range(self.config, monster_id)
        if not span:
            return "不在野外出现"
        low, high = span
        floors = []
        for floor in range(1, (len(self.config.bosses) + 2) * tower.BOSS_EVERY):
            info = tower.floor_info(self.config, floor)
            if not info["boss"] and low <= info["level"] <= high:
                floors.append(floor)
        text = f"Lv.{low} 起" if high >= tower.MAX_LEVEL else f"Lv.{low}~{high}"
        if not floors:
            return text
        return text + (f"，无尽塔第 {floors[0]} 层起" if high >= tower.MAX_LEVEL else f"，无尽塔第 {floors[0]}~{floors[-1]} 层")

    def _item(self, d: Dict, inventory: Dict[str, int]) -> List[str]:
        lines = [
            f"📦 道具 · {d.get('name')} {'★' * d.get('rarity', 1)}",
            LINE,
            d.get("description", ""),
        ]
        if d.get("shop_available") and d.get("price", 0) > 0:
            lines.append(f"售价：{'💎' if d.get('currency') == 'diamonds' else '💰'}{d['price']}")
        else:
            bosses = [
                b.get("name", bid) for bid, b in self.config.bosses.items()
                if any(x.get("item_id") == d.get("id") for x in (b.get("rewards") or {}).get("drops", []))
            ]
            source = OBTAIN_NAMES.get(d.get("obtain_method"), "")
            lines.append("商店不出售" + (f"，来自{source}" if source else "") + (f"，掉落自 {'、'.join(bosses)}" if bosses else ""))
        can_sell = d.get("sellable") and d.get("sell_price", 0) > 0
        lines.append(f"回收：💰{d['sell_price']}" if can_sell else "不可出售")
        lines.append(f"当前持有：{inventory.get(d.get('id'), 0)} 个")

        equip = describe_equip(get_equip_spec(d), self.config.types)
        if equip:
            lines.append(f"携带效果：{equip}")
        usage = self._usage(d)
        if usage:
            lines.append(f"💡 {usage}")
        return lines

    @staticmethod
    def _usage(d: Dict) -> str:
        name, kind, effect = d.get("name"), d.get("type"), d.get("effect") or {}
        if effect.get("equip"):
            return f"发送「精灵使用 {name} <精灵序号>」携带；用魔力结晶可强化装备位"
        if effect.get("train_cost"):
            return f"发送「精灵使用 {name} <精灵序号> <生命|攻击|防御|特攻|特防|速度>」"
        if effect.get("passive_luck"):
            return "放在背包里自动生效"
        if kind == "capture":
            return f"战斗中发送「精灵捕捉 {name}」"
        if effect.get("battle_buff"):
            return f"战斗中发送「精灵道具 {name}」"
        if kind in ("heal", "cure_status", "full_restore"):
            return f"「精灵使用 {name} <精灵序号>」，战斗中用「精灵道具 {name}」"
        if "技能遗忘" in (name or "") or effect.get("forget_skill"):
            return f"发送「精灵使用 {name} <精灵序号> [技能位置]」"
        if kind in ("revive", "exp", "special", "evolution") or effect.get("enhance_cost") or effect.get("reroll_nature"):
            return f"发送「精灵使用 {name} <精灵序号>」"
        if kind in ("stamina", "buff", "tool", "gift", "subscription") or effect.get("exchange_count"):
            return f"发送「精灵使用 {name}」"
        return ""

    def _skill(self, d: Dict) -> List[str]:
        skill_type = d.get("type", "normal")
        type_text = self._types([skill_type]) if skill_type in self.config.types else "普通"
        lines = [
            f"📜 技能 · {d.get('name')}",
            LINE,
            d.get("description", ""),
            f"{type_text} | {CATEGORY_NAMES.get(d.get('category'), '变化')}技能 | 威力 {d.get('power') or '—'}"
            f" | 命中 {d.get('accuracy', 100)}%" + (f" | 先制 +{d['priority']}" if d.get("priority") else ""),
        ]
        effects = [text for text in map(self._effect, d.get("effects") or []) if text]
        if effects:
            lines.append("效果：" + "；".join(effects))

        learners = [
            m.get("name", mid) for mid, m in self.config.monsters.items()
            if d.get("id") in m.get("skills", []) or d.get("id") in (m.get("learnable_skills") or {}).values()
        ]
        if learners:
            lines.append("可习得精灵：" + "、".join(learners))
        return lines

    @staticmethod
    def _effect(e: Dict) -> str:
        kind = STATUS_ALIASES.get(e.get("type"), e.get("type", ""))
        value, chance = e.get("value", 0), e.get("chance", 100)
        prefix = f"{chance}% 概率" if chance < 100 else ""
        if kind in STATUS_NAMES_CN:
            return f"{prefix}使对手{STATUS_NAMES_CN[kind]}"
        if kind.endswith(("_up", "_down")) and kind != "crit_up":
            stat, way = kind.rsplit("_", 1)
            on_self = e.get("target", "self" if way == "up" else "enemy") == "self"
            is_percent = "duration" in e or abs(value) > STAT_STAGE_MAX
            return (
                f"{prefix}{'自身' if on_self else '对手'}{STAT_NAMES_CN.get(stat, stat)}"
                f"{'提升' if way == 'up' else '降低'} {abs(value)}%" if is_percent else
                f"{prefix}{'自身' if on_self else '对手'}{STAT_NAMES_CN.get(stat, stat)}"
                f"{'提升' if way == 'up' else '降低'} {abs(value) or 1} 级"
            ) + (f"，持续 {e['duration']} 回合" if e.get("duration") else "")
        return {
            "critical": "容易击中要害",
            "crit_up": "容易击中要害",
            "heal": f"恢复自身 {value}% HP",
            "regen": f"每回合恢复 {value}% HP，持续 {e.get('duration', 3)} 回合",
            "protect": "本回合免疫对手技能，连续使用成功率减半",
            "recoil": f"自身承受所造成伤害的 {value}%",
            "leech_seed": "每回合吸取对手 1/16 HP，换下场后解除",
            "nightmare": f"对手每回合损失 1/16 HP，持续 {e.get('turns', 4)} 回合",
            "trap": f"对手每回合损失 1/16 HP，持续 {e.get('turns', 4)} 回合",
        }.get(kind, "")

    def _boss(self, d: Dict) -> List[str]:
        rewards = d.get("rewards") or {}
        lines = [
            f"👹 首领 · {d.get('name')} Lv.{d.get('level', '?')}",
            LINE,
            d.get("description", ""),
            f"属性：{self._types(d.get('types', []))}",
            f"受击：{self._matchups(d.get('types', []))}",
            *self._stats(d.get("base_stats") or {}),
            "技能：" + "、".join(self._name("skills", s) for s in d.get("skills", [])),
            f"把守：无尽塔第 {tower.boss_floor(self.config, d['id'])} 层",
            f"首通奖励：✨{rewards.get('exp', 0)} 💰{rewards.get('coins', 0)} 💎{rewards.get('diamonds', 0)}",
        ]
        drops = [
            f"{self._name('items', x.get('item_id'))}×{x.get('amount', 1)}({x.get('chance', 0):.0%})"
            for x in rewards.get("drops", [])
        ]
        if drops:
            lines.append("掉落：" + "、".join(drops))
        return lines
