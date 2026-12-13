"""自动战斗与连打：由程序代替玩家出招，一条指令打到结束，只发一份汇总。"""

from __future__ import annotations

from typing import TYPE_CHECKING, Awaitable, Callable, Dict, List, Tuple, Union

from astrbot.api.event import AstrMessageEvent

from ..core.battle.models import ActionType, BattleAction, TurnResult

if TYPE_CHECKING:
    from .battle_handlers import BattleHandlers

MAX_RUNS = 10     # 一次最多连打几场
TURN_LIMIT = 100  # 自动战斗的回合上限，超过后交还给玩家
RARE_STARS = 5    # 连打时遇到还没有的这个星级的精灵就停下

# 开一场战斗：返回 (战斗, 标题, 随战斗保存的数据)，不能开战时返回原因
Begin = Callable[[List[Dict]], Awaitable[Union[str, Tuple]]]


def parse_runs(text: str) -> int:
    """解析连打次数，如「5」「5次」；不是有效次数时返回 0"""
    digits = text.strip().removesuffix("次").removesuffix("场")
    return int(digits) if digits.isdecimal() and len(digits) < 4 and int(digits) <= MAX_RUNS else 0


def _name(m: Dict) -> str:
    return m.get("nickname") or m.get("name", "???")


class AutoBattle:
    def __init__(self, battles: "BattleHandlers"):
        self.battles = battles
        self.config = battles.config
        self.pm = battles.pm
        self._busy: set = set()

    def is_busy(self, user_id: str) -> bool:
        """自动战斗执行期间不处理该玩家的其他指令，避免队伍数据互相覆盖"""
        return user_id in self._busy

    async def _play(self, battle) -> TurnResult:
        """一直打到战斗结束或达到回合上限"""
        system = self.battles.battle_system
        ai = system.ai_controller
        result = TurnResult(turn_number=battle.turn_count)
        for _ in range(TURN_LIMIT):
            me = battle.player_monster
            if me.get("current_hp", 0) <= 0:
                action = BattleAction(
                    ActionType.SWITCH, me.get("instance_id", ""), switch_to_id=ai.pick_replacement(battle)["instance_id"]
                )
            else:
                action = BattleAction(ActionType.SKILL, me.get("instance_id", ""), skill_id=ai.pick_player_skill(battle))
            result = await system.process_turn(battle, action)
            if result.battle_ended:
                break
        return result

    @staticmethod
    def _team_lines(team: List[Dict], before: Dict[str, Dict]) -> List[str]:
        lines = []
        for m in team:
            old = before.get(m["instance_id"], m)["level"]
            level = f"Lv.{old}→{m['level']}" if m["level"] > old else f"Lv.{m['level']}"
            hp = m.get("current_hp", 0)
            lines.append(f"{'❤️' if hp > 0 else '💀'} {_name(m)} {level} HP {hp}/{m.get('max_hp', 1)}")
        return lines

    # ==================== 单场 ====================

    async def finish(self, event: AstrMessageEvent, user_id: str, umo: str, battle, state_data: dict):
        """把当前这场战斗自动打完"""
        text = ""
        self._busy.add(user_id)
        try:
            result = await self._play(battle)
            if result.battle_ended:
                foe = battle.enemy_monster
                verb = "击败了" if result.winner == "player" else "败给了"
                lines = [f"🤖 自动战斗，第 {battle.turn_count} 回合{verb} {_name(foe)} Lv.{foe.get('level', 1)}"]
                lines += self._team_lines(battle.player_team, {})
                lines += ["", *await self.battles.settle(user_id, umo, battle, result, state_data)]
                text = "\n".join(lines)
            else:
                await self.battles.save_team(battle)
        finally:
            self._busy.discard(user_id)
        if text:
            await self.battles.recall_battle_message(event, user_id)
            yield event.plain_result(text)
            return
        title = f"🤖 又打了 {TURN_LIMIT} 回合仍未分出胜负，请手动继续"
        async for resp in self.battles.send_battle_start(event, battle, title):
            yield resp

    # ==================== 连打 ====================

    async def run_many(self, event: AstrMessageEvent, user_id: str, title: str, times: int, begin: Begin):
        """连续自动战斗，体力不足、战败或遇到珍稀精灵时提前停下"""
        self._busy.add(user_id)
        try:
            summary, pending = await self._run(event, user_id, title, times, begin)
        finally:
            self._busy.discard(user_id)
        yield event.plain_result(summary)
        if pending:
            async for resp in self.battles.send_battle_start(event, *pending):
                yield resp

    async def _run(self, event: AstrMessageEvent, user_id: str, title: str, times: int, begin: Begin):
        """返回 (汇总文本, 交给玩家继续的 (战斗, 标题))"""
        before = await self.pm.get_player(user_id)
        bag_before = await self.pm.get_inventory(user_id)
        owned = {m["instance_id"]: m for m in await self.pm.get_monsters(user_id)}
        species = {m.get("template_id") for m in owned.values()}
        wins = fights = exp = 0
        stop, notes, pending = [], [], None

        while fights < times:
            team = await self.pm.get_team(user_id)
            if not any(m.get("current_hp", 0) > 0 for m in team):
                stop = ["💀 队伍中没有可战斗的精灵了，发送「精灵治疗」恢复"]
                break
            started = await begin(team)
            if isinstance(started, str):
                if not fights:
                    return started, None
                stop = [started]
                break
            battle, battle_title, state_data = started
            foe = battle.enemy_monster
            stars = foe.get("rarity", 3)
            await self.battles.prepare(user_id, battle)
            result = None
            if stars < RARE_STARS or foe.get("template_id") in species:
                result = await self._play(battle)
            if not result or not result.battle_ended:
                await self.battles.save_team(battle)
                await self.battles.register(event, user_id, battle, state_data)
                stop = [
                    f"⏳ 与 {_name(foe)} 打了 {TURN_LIMIT} 回合仍未分出胜负，请手动继续" if result
                    else f"🌟 遇到还没有的 {'⭐' * stars} {_name(foe)}，已停下，要不要捕捉由你决定"
                ]
                pending = (battle, battle_title)
                break
            fights += 1
            lines = await self.battles.settle(user_id, event.unified_msg_origin, battle, result, state_data)
            if result.winner != "player":
                stop = [f"第 {fights} 场败给了 {_name(foe)} Lv.{foe.get('level', 1)}", *lines]
                break
            wins += 1
            exp += battle.exp_gained
            notes += battle.notes

        after = await self.pm.get_player(user_id)
        loot = [
            f"{(self.config.get_item('items', item_id) or {}).get('name', item_id)}×{count - bag_before.get(item_id, 0)}"
            for item_id, count in (await self.pm.get_inventory(user_id)).items()
            if count > bag_before.get(item_id, 0)
        ]
        lines = [f"🤖 {title}：连打 {fights} 场，胜 {wins} 场", "━━━━━━━━━━━━━━━━━━━━"]
        if wins:
            gains = [f"✨{exp} 精灵经验", f"💰{after['coins'] - before['coins']} 金币"]
            if after["diamonds"] > before["diamonds"]:
                gains.append(f"💎{after['diamonds'] - before['diamonds']} 钻石")
            lines.append("获得 " + "、".join(gains))
        if loot:
            lines.append("📦 " + "、".join(loot))
        if after["level"] > before["level"]:
            lines.append(f"🎓 训练师 Lv.{before['level']}→{after['level']}")
        lines += self._team_lines(await self.pm.get_team(user_id), owned)
        lines += dict.fromkeys(notes)
        lines.append(f"⚡ 剩余体力 {after['stamina']}/{after['max_stamina']}")
        if stop:
            lines += ["", *stop]
        return "\n".join(lines), pending
