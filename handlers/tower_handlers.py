"""无尽塔指令：查看下一层对手并领取每日补给、挑战、结算。"""

from __future__ import annotations

import copy
from typing import TYPE_CHECKING, Dict, List

from astrbot.api.event import AstrMessageEvent

from ..core import tower
from ..core.battle.constants import TRAINER_EXP_PER_LEVEL

if TYPE_CHECKING:
    from ..core.battle.models import BattleState
    from ..main import SpiritGamePlugin

LINE = "━━━━━━━━━━━━━━━━━━━━"


def full_hp_copies(team: List[Dict]) -> List[Dict]:
    """队伍的满血副本：塔内与切磋的伤势不影响平时的精灵"""
    copies = copy.deepcopy(team)
    for m in copies:
        m.update(current_hp=m.get("max_hp", 1), status=None, status_turns=0)
    return copies


class TowerHandlers:
    def __init__(self, plugin: "SpiritGamePlugin"):
        self.plugin = plugin
        self.config = plugin.game_config
        self.pm = plugin.player_manager

    def _reward_text(self, reward: Dict) -> str:
        parts = [f"💰{reward['coins']} 金币"] if reward["coins"] else []
        if reward["diamonds"]:
            parts.append(f"💎{reward['diamonds']} 钻石")
        for item_id, amount in reward["items"]:
            parts.append(f"📦{(self.config.get_item('items', item_id) or {}).get('name', item_id)}×{amount}")
        return "、".join(parts)

    async def _give(self, user_id: str, reward: Dict) -> None:
        await self.pm.add_currency(user_id, coins=reward["coins"], diamonds=reward["diamonds"])
        for item_id, amount in reward["items"]:
            await self.pm.add_item(user_id, item_id, amount)

    async def cmd_tower(self, event: AstrMessageEvent, action: str = ""):
        """
        不填：查看下一层阵容并领取每日补给；填「挑战」：开始挑战下一层
        指令: 精灵爬塔 [挑战]
        """
        user_id = event.get_sender_id()
        player = await self.pm.get_player(user_id)
        if not player:
            yield event.plain_result("❌ 你还不是训练师哦，发送「精灵注册」")
            return
        action = (action or "").strip()
        if action in ("挑战", "开始"):
            async for resp in self._challenge(event, user_id, player):
                yield resp
            return
        if action:
            yield event.plain_result("❌ 用法：「精灵爬塔」查看下一层，「精灵爬塔 挑战」开始挑战")
            return

        best = player.get("tower_floor") or 0
        info = tower.build_floor(self.config, best + 1)
        types = self.config.types
        enemies = "、".join(
            f"{e['name']}{''.join(types.get(t, {}).get('icon', '') for t in e.get('types', []))}"
            for e in info["enemies"]
        )
        weather = (self.config.get_item("weathers", info["weather"]) or {}).get("name", "晴朗")
        lines = [f"🗼 无尽塔 · 已通过 {best} 层"]
        if best and await self.pm.use_daily_quota(user_id, "tower_supply", 1) >= 0:
            supply = tower.daily_supply(self.config, best)
            await self._give(user_id, supply)
            lines.append(f"🎁 今日补给：{self._reward_text(supply)}")
        lines += [
            LINE,
            f"下一层：第 {info['floor']} 层" + ("（守层者）" if info["guardian"] else ""),
            f"对手：{enemies}",
            f"等级：Lv.{info['level']} | 天气：{weather}",
            f"通关奖励：{self._reward_text(tower.floor_reward(self.config, info['floor']))}",
            LINE,
            "塔内全队满血出战，不能用道具和捕捉，伤势不带出塔外",
            f"💡 发送「精灵爬塔 挑战」开始（消耗 {self.plugin.tower_stamina_cost} 体力）",
        ]
        yield event.plain_result("\n".join(lines))

    async def _challenge(self, event: AstrMessageEvent, user_id: str, player: Dict):
        battles = self.plugin.battle_handlers
        if battles.has_active_battle(user_id):
            yield event.plain_result("⚔️ 你还有未结束的战斗，请先打完或发送「精灵退出」")
            return
        if self.plugin.world_manager.get_active_map(user_id):
            yield event.plain_result("🗺️ 你正在探索中，请先发送「精灵退出」离开地图")
            return
        team = await self.pm.get_team(user_id)
        if not team:
            yield event.plain_result("❌ 队伍为空！\n发送「精灵上阵 序号」来组建队伍")
            return
        cost = self.plugin.tower_stamina_cost
        if not await self.pm.consume_stamina(user_id, cost):
            yield event.plain_result(f"❌ 体力不足！需要 ⚡{cost}，当前 ⚡{player['stamina']}")
            return

        info = tower.build_floor(self.config, (player.get("tower_floor") or 0) + 1)
        battle = self.plugin.battle_system.create_tower_battle(
            user_id, full_hp_copies(team), info["enemies"], info["weather"], f"第 {info['floor']} 层"
        )
        await self.plugin.db.async_set_game_state(
            user_id, "battling", {"tower_floor": info["floor"], "from_explore": False}
        )
        battles.set_active_battle(event.unified_msg_origin, battle, user_id)
        async for resp in battles.send_battle_start(event, battle, "🗼 挑战开始！"):
            yield resp

    async def finish(self, user_id: str, battle: "BattleState", winner: str, floor: int) -> str:
        """结算一层，返回结果文本（不改动塔外精灵的血量）"""
        if winner != "player":
            return (
                f"💀 挑战第 {floor} 层失败，最高层仍是第 {floor - 1} 层\n"
                "💡 塔外的精灵不受影响，提升等级、装备或调整属性搭配后再来"
            )
        # 战斗期间进度已变动（例如被后台修改）时不重复发奖
        if not await self.plugin.db.async_clear_tower_floor(user_id, floor):
            return f"🏆 战胜了第 {floor} 层的对手，但该层已经结算过，没有奖励"

        reward = tower.floor_reward(self.config, floor)
        await self._give(user_id, reward)
        rate = self.plugin.exp_multiplier * await self.pm.get_buff_multiplier(user_id, "exp_rate")
        exp = int(battle.exp_gained * rate)
        trainer_exp = int(max(e.get("level", 1) for e in battle.enemy_team) * TRAINER_EXP_PER_LEVEL * rate)
        trainer = await self.pm.add_exp(user_id, trainer_exp)
        lines = [
            f"🏆 通过第 {floor} 层！",
            LINE,
            f"获得 {self._reward_text(reward)}",
            f"获得 ✨{exp} 精灵经验、🎓{trainer_exp} 训练师经验",
        ]
        if trainer.get("leveled_up"):
            lines.append(f"🎓 训练师升到了 Lv.{trainer['new_level']}！")
        lines += await self.plugin.battle_handlers.grant_monster_exp(await self.pm.get_team(user_id), exp)
        lines.append("💡 发送「精灵爬塔」查看下一层，「精灵爬塔 挑战」直接继续")
        return "\n".join(lines)
