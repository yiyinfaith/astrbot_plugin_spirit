"""无尽塔指令：挑战下一层或重打已通过的层，胜利后结算首通奖励、宝箱与事件。"""

from __future__ import annotations

import copy
from typing import TYPE_CHECKING, Dict, List

from astrbot.api.event import AstrMessageEvent

from ..core import tower
from ..core.monster import MonsterInstance
from .auto_battle import MAX_RUNS, parse_runs

if TYPE_CHECKING:
    from ..main import SpiritGamePlugin


def full_hp_copies(team: List[Dict]) -> List[Dict]:
    """队伍的满血副本：切磋的伤势不影响平时的精灵"""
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
            parts.append(f"📦{self.config.get_item('items', item_id).get('name', item_id)}×{amount}")
        return "、".join(parts)

    async def _give(self, user_id: str, reward: Dict) -> None:
        await self.pm.add_currency(user_id, coins=reward["coins"], diamonds=reward["diamonds"])
        for item_id, amount in reward["items"]:
            await self.pm.add_item(user_id, item_id, amount)

    def floor_text(self, floor: int) -> str:
        """一层的简介，如「第 10 层（👹 森林守护者 Lv.15）」"""
        info = tower.floor_info(self.config, floor)
        boss = f"👹 {info['boss'].get('name', info['boss_id'])} " if info["boss"] else ""
        return f"第 {floor} 层（{boss}Lv.{info['level']}）"

    async def cmd_tower(self, event: AstrMessageEvent, floor_text: str = "", runs_text: str = ""):
        """
        不填：挑战下一层；填层数：重打已通过的层；再填次数：自动连打
        指令: 精灵爬塔 [层数] [次数]
        """
        user_id = event.get_sender_id()
        battles = self.plugin.battle_handlers
        player = await self.pm.get_player(user_id)
        team, reply = await battles.ready_team(event, player)
        if reply:
            yield reply
            return

        next_floor = (player.get("tower_floor") or 0) + 1
        floor_text, runs_text = (floor_text or "").strip(), (runs_text or "").strip()
        digits = floor_text.removeprefix("第").removesuffix("层")
        floor = next_floor if not floor_text else int(digits) if digits.isdecimal() and len(digits) < 8 else 0
        if not 1 <= floor <= next_floor:
            yield event.plain_result(
                f"❌ 你现在可以挑战第 1~{next_floor} 层\n"
                "💡 「精灵爬塔」挑战下一层，「精灵爬塔 层数」重打已通过的层，「精灵爬塔 层数 次数」自动连打"
            )
            return
        runs = parse_runs(runs_text)
        if runs_text and not runs:
            yield event.plain_result(f"❌ 连打次数请填 1~{MAX_RUNS}，如「精灵爬塔 {floor} 5」")
            return
        info = tower.floor_info(self.config, floor)
        if runs and (floor == next_floor or info["boss"]):
            reason = "还没有通过" if floor == next_floor else "有首领把守"
            yield event.plain_result(
                f"❌ 第 {floor} 层{reason}，不能连打\n"
                f"💡 连打只支持已通过的普通层，这一层请发送「精灵爬塔 {floor}」"
            )
            return

        async def begin(team: List[Dict]):
            return await self._begin(user_id, team, info, replay=floor < next_floor)

        if runs:
            async for resp in battles.auto.run_many(event, user_id, f"无尽塔第 {floor} 层", runs, begin):
                yield resp
            return
        started = await begin(team)
        if isinstance(started, str):
            yield event.plain_result(started)
            return
        async for resp in battles.start_battle(event, user_id, *started):
            yield resp

    async def _begin(self, user_id: str, team: List[Dict], info: Dict, replay: bool):
        """扣除体力并生成一层的战斗；不能开战时返回原因"""
        floor = info["floor"]
        cost = self.plugin.tower_stamina_cost * (tower.BOSS_STAMINA if info["boss"] else 1)
        if not await self.pm.consume_stamina(user_id, cost):
            current, _ = await self.pm.get_stamina(user_id)
            return f"❌ 体力不足！{self.floor_text(floor)}需要 ⚡{cost}，当前 ⚡{current}"
        battle = await self._create_battle(user_id, team, info)
        if not battle:
            await self.pm.restore_stamina(user_id, cost)
            return "❌ 创建战斗失败，体力已退回"

        title = f"🗼 无尽塔 · 第 {floor} 层" + ("（重打）" if replay else "")
        if await self.pm.use_charge(user_id, self.pm.BLESSING):
            for m in battle.player_team:
                for stat in ("attack", "sp_attack"):
                    m[f"_buff_{stat}"] = tower.BLESSING["percent"]
                    m[f"_buff_{stat}_turns"] = tower.BLESSING["turns"]
            title += f"\n💪 力量祝福生效：攻击、特攻提升 {tower.BLESSING['percent']}%（{tower.BLESSING['turns']} 回合）"
        return battle, title, {"tower_floor": floor}

    async def _create_battle(self, user_id: str, team: List[Dict], info: Dict):
        system, weather = self.plugin.battle_system, tower.roll_weather(self.config)
        if info["boss"]:
            return system.create_boss_battle(
                user_id, team, info["boss_id"], weather, level=info["level"], power=info["power"]
            )
        if not self.config.monsters:
            return None
        template = tower.roll_wild(self.config, info["level"], await self.pm.get_rare_multiplier(user_id))
        monster = MonsterInstance.from_template(template, level=info["level"], config_manager=self.config).to_dict()
        tower.strengthen(monster, info["power"])
        return system.create_wild_battle(user_id, team, monster, weather)

    async def settle(self, user_id: str, floor: int) -> List[str]:
        """通过一层后的结算（战胜或捕捉），返回结果文本"""
        lines = []
        if await self.plugin.db.async_clear_tower_floor(user_id, floor):
            reward = tower.first_clear_reward(self.config, floor)
            await self._give(user_id, reward)
            lines.append(f"🗼 首次通过第 {floor} 层！获得 {self._reward_text(reward)}")
        event_text = await self._event(user_id, tower.floor_info(self.config, floor)["level"])
        if event_text:
            lines.append(event_text)
        best = (await self.pm.get_player(user_id)).get("tower_floor") or 0
        lines.append(f"💡 发送「精灵爬塔」挑战{self.floor_text(best + 1)}")
        return lines

    async def _event(self, user_id: str, level: int) -> str:
        p = self.plugin
        luck = await self.pm.get_rare_multiplier(user_id)
        radar = await self.pm.use_charge(user_id, self.pm.RADAR)
        kind = "rare_chest" if radar else tower.roll_event(p.treasure_rate, p.rare_treasure_rate * luck, p.event_rate)
        if kind in ("chest", "rare_chest"):
            reward = tower.open_chest(self.config, level, kind == "rare_chest")
            await self._give(user_id, reward)
            return f"{'🌟 发现稀有宝箱' if kind == 'rare_chest' else '🎁 发现宝箱'}：{self._reward_text(reward)}"
        if kind == "heal":
            await self.pm.change_team_hp(user_id, tower.HEAL_PERCENT)
            return f"💚 发现治愈泉水，队伍中未倒下的精灵恢复 {tower.HEAL_PERCENT}% HP"
        if kind == "blessing":
            await self.pm.add_charges(user_id, self.pm.BLESSING, 1, "力量祝福", stack=False)
            return f"⬆️ 获得力量祝福，下次爬塔开局攻击、特攻提升 {tower.BLESSING['percent']}%"
        if kind == "trap":
            await self.pm.change_team_hp(user_id, -tower.TRAP_PERCENT)
            return f"💥 踩中陷阱，队伍精灵损失 {tower.TRAP_PERCENT}% HP"
        return ""

    async def skip_floor(self, user_id: str) -> str:
        """使用传送石跳过下一层，返回失败原因，成功为空字符串"""
        floor = ((await self.pm.get_player(user_id)).get("tower_floor") or 0) + 1
        if tower.floor_info(self.config, floor)["boss"]:
            return f"{self.floor_text(floor)}有首领把守，不能跳过"
        return "" if await self.plugin.db.async_clear_tower_floor(user_id, floor) else "楼层进度刚刚发生变化，请重试"
