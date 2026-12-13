"""按名称查询精灵图鉴、道具、技能与首领资料，供「精灵详情 <名称>」使用。"""

from __future__ import annotations

from typing import TYPE_CHECKING, Dict, List, Tuple

from .battle.constants import STAT_NAMES_CN, STAT_STAGE_MAX, STATUS_ALIASES, STATUS_NAMES_CN
from .formulas import GameFormulas

if TYPE_CHECKING:
    from .config_manager import ConfigManager

LINE = "━━━━━━━━━━━━━━━━━━━━"
KINDS = (("monsters", "精灵"), ("items", "道具"), ("skills", "技能"), ("bosses", "首领"))
MAX_CANDIDATES = 12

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

    def describe(self, name: str, inventory: Dict[str, int]) -> str:
        """名称唯一（或同名）时展示资料，有多个相近名称时列出候选。"""
        found, is_exact = self.search(name)
        if not found:
            return (
                f"❌ 没有找到「{name}」\n"
                "可以填背包序号查看自己的精灵，或填精灵、道具、技能、首领的名称"
            )
        if len(found) > 1 and not is_exact:
            lines = [f"🔎 找到 {len(found)} 个包含「{name}」的结果：", LINE]
            lines += [f"• {d.get('name', '???')}（{label}）" for _, label, d in found[:MAX_CANDIDATES]]
            if len(found) > MAX_CANDIDATES:
                lines.append(f"… 还有 {len(found) - MAX_CANDIDATES} 个，请输入更完整的名称")
            lines += [LINE, "💡 发送「精灵详情 完整名称」查看"]
            return "\n".join(lines)

        renderers = {
            "monsters": self._monster,
            "items": lambda d: self._item(d, inventory),
            "skills": self._skill,
            "bosses": self._boss,
        }
        return "\n\n".join("\n".join(renderers[kind](data)) for kind, _, data in found)

    # ---------- 公共片段 ----------

    def _name(self, kind: str, item_id: str) -> str:
        return (self.config.get_item(kind, item_id) or {}).get("name", item_id)

    def _types(self, types: List[str]) -> str:
        chart = self.config.types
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

    def _monster(self, d: Dict) -> List[str]:
        stats = d.get("base_stats") or {}
        lines = [
            f"📖 精灵图鉴 · {d.get('name')} {'⭐' * d.get('rarity', 3)}",
            LINE,
            d.get("description", ""),
            f"属性：{self._types(d.get('types', []))}",
            f"受击：{self._matchups(d.get('types', []))}",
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

        regions = []
        for rid, r in self.config.regions.items():
            if any(w.get("monster_id") == d.get("id") for w in r.get("wild_monsters", [])):
                low, high = (r.get("level_range") or [1, 10])[:2]
                regions.append(f"{r.get('name', rid)}(Lv.{low}-{high})")
        lines.append("出没区域：" + ("、".join(regions) or "无（快速战斗可能遇到）"))
        return lines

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
            lines.append("商店不出售" + (f"，掉落自 {'、'.join(bosses)}" if bosses else ""))
        can_sell = d.get("sellable") and d.get("sell_price", 0) > 0
        lines.append(f"回收：💰{d['sell_price']}" if can_sell else "不可出售")
        lines.append(f"当前持有：{inventory.get(d.get('id'), 0)} 个")

        usage = self._usage(d)
        if usage:
            lines.append(f"💡 {usage}")
        return lines

    @staticmethod
    def _usage(d: Dict) -> str:
        name, kind, effect = d.get("name"), d.get("type"), d.get("effect") or {}
        if kind == "capture":
            return f"战斗中发送「精灵捕捉 {name}」"
        if effect.get("battle_buff"):
            return f"战斗中发送「精灵道具 {name}」"
        if kind in ("heal", "cure_status", "full_restore"):
            return f"「精灵使用 {name} <精灵序号>」，战斗中用「精灵道具 {name}」"
        if kind in ("revive", "exp", "special"):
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
        regions = [
            r.get("name", rid) for rid, r in self.config.regions.items()
            if d.get("id") == r.get("boss") or d.get("id") in (r.get("boss_ids") or [])
        ]
        lines = [
            f"👹 首领 · {d.get('name')} Lv.{d.get('level', '?')}",
            LINE,
            d.get("description", ""),
            f"属性：{self._types(d.get('types', []))}",
            f"受击：{self._matchups(d.get('types', []))}",
            *self._stats(d.get("base_stats") or {}),
            "技能：" + "、".join(self._name("skills", s) for s in d.get("skills", [])),
            "所在区域：" + ("、".join(regions) or "暂无"),
            f"首通奖励：✨{rewards.get('exp', 0)} 💰{rewards.get('coins', 0)} 💎{rewards.get('diamonds', 0)}",
        ]
        drops = [
            f"{self._name('items', x.get('item_id'))}×{x.get('amount', 1)}({x.get('chance', 0):.0%})"
            for x in rewards.get("drops", [])
        ]
        if drops:
            lines.append("掉落：" + "、".join(drops))
        return lines
