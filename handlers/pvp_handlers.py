"""玩家切磋：邀请、轮流出手、超时判负与积分结算。对局只存在于内存，不占用存档中的战斗状态。"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Dict, List, Optional, Tuple

from astrbot.api.event import AstrMessageEvent
from astrbot.api.message_components import At, Plain

from ..core.battle.constants import STRUGGLE_ID
from ..core.battle.models import ActionType, BattleAction, BattleState
from ..core.monster import MonsterInstance
from .tower_handlers import full_hp_copies

if TYPE_CHECKING:
    from ..main import SpiritGamePlugin

PVP_LEVEL = 50  # 双方精灵统一按该等级计算属性
INVITE_SECONDS = 120
TURN_SECONDS = 120  # 超过该时间未出手，对手可判其负
STALE_SECONDS = 900  # 双方都不再操作时自动作废
MAX_ROUNDS = 40
REWARD_LIMIT = 5  # 每人每天可领奖的切磋场数
WIN_COINS, LOSE_COINS = 300, 100
LINE = "━━━━━━━━━━━━━━━━━━━━"


@dataclass
class Invite:
    from_id: str
    from_name: str
    place: str
    created: float


@dataclass
class Match:
    battle: BattleState
    users: Tuple[str, str]  # (player 方, enemy 方)
    names: Tuple[str, str]
    place: str
    last_action: float

    def is_player(self, user_id: str) -> bool:
        return user_id == self.users[0]

    def name(self, is_player: bool) -> str:
        return self.names[0 if is_player else 1]

    def user(self, is_player: bool) -> str:
        return self.users[0 if is_player else 1]

    def side(self, is_player: bool) -> Tuple[List[Dict], int]:
        """该方的 (队伍, 出战位置)"""
        b = self.battle
        return (b.player_team, b.player_active_index) if is_player else (b.enemy_team, b.enemy_active_index)


def _place(event: AstrMessageEvent) -> str:
    """同一个群视为同一场地（兼容会话隔离时每人会话不同的情况）"""
    return f"{event.get_platform_name()}:{event.get_group_id() or event.unified_msg_origin}"


class PvpHandlers:
    def __init__(self, plugin: "SpiritGamePlugin"):
        self.plugin = plugin
        self.config = plugin.game_config
        self.pm = plugin.player_manager
        self.battle_system = plugin.battle_system
        self._invites: Dict[str, Invite] = {}  # 被邀请者 -> 邀请
        self._matches: Dict[str, Match] = {}  # 双方各占一个键，指向同一场

    # ==================== 状态 ====================

    def get_match(self, user_id: str) -> Optional[Match]:
        match = self._matches.get(user_id)
        if match and time.time() - match.last_action > STALE_SECONDS:
            self._drop(match)
            return None
        return match

    def _drop(self, match: Match) -> None:
        match.battle.is_active = False
        for uid in match.users:
            if self._matches.get(uid) is match:
                del self._matches[uid]

    def clear_player(self, user_id: str) -> int:
        self._invites.pop(user_id, None)
        match = self._matches.get(user_id)
        if match:
            self._drop(match)
        return 1 if match else 0

    def clear_all(self) -> int:
        count = len({id(m) for m in self._matches.values()})
        self._matches.clear()
        self._invites.clear()
        return count

    def _get_invite(self, user_id: str) -> Optional[Invite]:
        invite = self._invites.get(user_id)
        if invite and time.time() - invite.created > INVITE_SECONDS:
            del self._invites[user_id]
            return None
        return invite

    # ==================== 邀请 ====================

    def _result(self, event: AstrMessageEvent, text: str, mention: str = ""):
        """群聊中 @ 需要操作的玩家；这类消息都要及时看到，始终直接展示"""
        if mention and event.get_group_id():
            return event.chain_result([At(qq=mention), Plain("\n" + text)])
        return self.plugin.battle_handlers.panel(event, text)

    async def cmd_pvp(self, event: AstrMessageEvent, args: str = ""):
        """
        邀请玩家切磋，或接受、拒绝邀请；切磋中再次发送可重看局面或判超时的对手负
        指令: 精灵切磋 <@玩家|玩家名> / 精灵切磋 接受 / 精灵切磋 拒绝
        """
        user_id = event.get_sender_id()
        args = (args or "").strip()
        player = await self.pm.get_player(user_id)
        if not player:
            yield event.plain_result("❌ 你还不是训练师哦，发送「精灵注册」")
            return

        match = self.get_match(user_id)
        if match:
            yield await self._show_or_claim(event, match, user_id)
            return

        invite = self._get_invite(user_id)
        if args in ("接受", "同意", "拒绝"):
            if not invite:
                yield event.plain_result("❌ 没有等待你回应的切磋邀请")
            elif invite.place != _place(event):
                yield event.plain_result("❌ 请在收到邀请的群聊中回应")
            elif args == "拒绝":
                del self._invites[user_id]
                yield self._result(event, f"🙅 {player['name']} 拒绝了切磋邀请", invite.from_id)
            elif self.plugin.player_lock(invite.from_id).locked():
                yield event.plain_result(f"⏳ {invite.from_name} 正在进行其他操作，请稍后再发送「精灵切磋 接受」")
            else:
                del self._invites[user_id]
                yield await self._start(event, invite.from_id, user_id)
            return

        target, error = await self._find_target(event, args)
        if error:
            yield event.plain_result(error)
            return
        if not target:
            yield event.plain_result(self._intro(player, invite))
            return
        yield await self._invite(event, player, target, invite)

    @staticmethod
    def _intro(player: Dict, invite: Optional[Invite]) -> str:
        lines = [
            f"🤺 切磋积分 {player['pvp_score']}（{player['pvp_wins']}胜 {player['pvp_losses']}负）",
            LINE,
            "发送「精灵切磋 @玩家」发起邀请，双方轮流出手",
            f"精灵统一按 Lv.{PVP_LEVEL} 计算并满血出战，不能用道具，不影响平时的血量",
            f"同一对手每天首场计分，每天前 {REWARD_LIMIT} 场有金币奖励",
        ]
        if invite:
            lines += [LINE, f"📨 {invite.from_name} 正在邀请你，发送「精灵切磋 接受」或「精灵切磋 拒绝」"]
        return "\n".join(lines)

    async def _invite(self, event: AstrMessageEvent, player: Dict, target: Dict, received: Optional[Invite]):
        user_id, target_id = player["user_id"], target["user_id"]
        if target_id == user_id:
            return event.plain_result("❌ 不能和自己切磋")
        error = await self._block_reason(user_id, "你") or await self._block_reason(target_id, target["name"])
        if error:
            return event.plain_result(f"❌ {error}")
        # 对方也刚好在邀请自己：直接开始
        if received and received.from_id == target_id and received.place == _place(event):
            self._invites.pop(user_id, None)
            return await self._start(event, target_id, user_id)
        pending = self._get_invite(target_id)
        if pending and pending.from_id != user_id:
            return event.plain_result(f"❌ {target['name']} 正在考虑别人的邀请，请稍后再试")
        self._invites[target_id] = Invite(user_id, player["name"], _place(event), time.time())
        return self._result(
            event,
            f"🤺 {player['name']} 向 {target['name']} 发起切磋！\n"
            f"请在 {INVITE_SECONDS // 60} 分钟内发送「精灵切磋 接受」或「精灵切磋 拒绝」",
            target_id,
        )

    async def _find_target(self, event: AstrMessageEvent, args: str) -> Tuple[Optional[Dict], str]:
        """优先取消息中 @ 的玩家，其次按玩家名或 ID 查找；都没填时返回 (None, "")"""
        self_id = str(event.get_self_id() or "")
        for comp in event.get_messages():
            if isinstance(comp, At) and str(comp.qq) not in (self_id, "all"):
                player = await self.pm.get_player(str(comp.qq))
                return (player, "") if player else (None, "❌ 对方还不是训练师，请 Ta 先发送「精灵注册」")
        query = args.lstrip("@").strip()
        if not query:
            return None, ""
        found = await self.plugin.db.async_find_players(query)
        if len(found) == 1:
            return found[0], ""
        return None, f"❌ 有多位玩家叫「{query}」，请直接 @ 对方" if found else f"❌ 没有找到玩家「{query}」"

    async def _block_reason(self, user_id: str, name: str) -> str:
        if self.plugin.battle_handlers.has_active_battle(user_id):
            return f"{name}正在战斗中，请先打完"
        if not await self.pm.get_team(user_id):
            return f"{name}的队伍为空，需要先用「精灵上阵」组建队伍"
        return ""

    # ==================== 对局 ====================

    async def _pvp_team(self, user_id: str, owner: str) -> List[Dict]:
        """按统一等级重算属性的满血副本，名字前加上主人以便区分"""
        team = []
        for data in full_hp_copies(await self.pm.get_team(user_id)):
            monster = MonsterInstance.from_dict({**data, "level": PVP_LEVEL}, self.config)
            monster.heal()
            fighter = monster.to_dict()
            fighter["nickname"] = f"{owner}的{monster.get_display_name()}"
            team.append(fighter)
        return team

    async def _start(self, event: AstrMessageEvent, challenger: str, accepter: str):
        users = (challenger, accepter)
        players = [await self.pm.get_player(uid) for uid in users]
        if not all(players):
            return event.plain_result("❌ 对方已不存在，切磋取消")
        names = [p["name"][:8] for p in players]
        if names[0] == names[1]:
            names = [f"{names[0]}A", f"{names[1]}B"]
        teams = [await self._pvp_team(uid, name) for uid, name in zip(users, names)]
        # 从这里到登记对局没有等待点，避免同一人同时开始两场
        for uid, name, team in zip(users, names, teams):
            if not team or self.plugin.battle_handlers.has_active_battle(uid):
                return event.plain_result(f"❌ {name} 正在战斗中或队伍为空，切磋取消")
        if self.plugin.player_lock(challenger).locked():
            return event.plain_result(f"⏳ {names[0]} 正在进行其他操作，请重新发起切磋")
        battle = self.battle_system.create_pvp_battle(challenger, *teams)
        match = Match(battle, users, (names[0], names[1]), _place(event), time.time())
        self._matches[challenger] = self._matches[accepter] = match
        return self._panel(event, match, f"🤺 切磋开始！{names[0]} VS {names[1]}")

    def _panel(self, event: AstrMessageEvent, match: Match, head: str):
        """双方状态与轮到谁行动"""
        turn, must_switch = self.battle_system.next_pvp_actor(match.battle)
        lines = [head, "", f"第 {match.battle.turn_count} 回合", "═" * 24]
        for side in (True, False):
            team, active = match.side(side)
            alive = sum(1 for m in team if m.get("current_hp", 0) > 0)
            lines.append(self.battle_system.renderer.get_monster_text(team[active], f"（剩余 {alive}/{len(team)}）"))
        lines.append("═" * 24)
        team, active = match.side(turn)
        if must_switch:
            lines += [f"💀 {match.name(turn)}，请发送「精灵切换 序号」换上替补：", *self._bench_lines(match, turn)]
        else:
            lines += [
                f"👉 轮到 {match.name(turn)} 出手（精灵技能 <1~4>）",
                *self.battle_system.renderer.get_skill_lines(team[active]),
                "💡 精灵切换 [序号] 换宠 | 精灵退出 认输",
            ]
        return self._result(event, "\n".join(lines), match.user(turn))

    @staticmethod
    def _bench_lines(match: Match, is_player: bool) -> List[str]:
        team, active = match.side(is_player)
        return [
            f"{i + 1}. {m['nickname']} HP:{m['current_hp']}/{m['max_hp']}"
            for i, m in enumerate(team) if i != active and m.get("current_hp", 0) > 0
        ]

    async def _show_or_claim(self, event: AstrMessageEvent, match: Match, user_id: str):
        """对手超时未出手则直接获胜，否则重看局面"""
        if match.place != _place(event):
            return event.plain_result("⚔️ 你在其他群聊还有未结束的切磋，可发送「精灵退出」认输")
        me = match.is_player(user_id)
        turn, _ = self.battle_system.next_pvp_actor(match.battle)
        waited = int(time.time() - match.last_action)
        if turn != me and waited >= TURN_SECONDS:
            reason = f"⏰ {match.name(turn)} 超过 {TURN_SECONDS // 60} 分钟没有出手"
            return await self._finish(event, match, me, reason)
        head = "🤺 切磋进行中"
        if turn != me:
            head += f"（对手再过 {TURN_SECONDS - waited} 秒不出手，发送「精灵切磋」可判其负）"
        return self._panel(event, match, head)

    def _turn_error(self, event: AstrMessageEvent, match: Match, user_id: str, switching: bool) -> str:
        if match.place != _place(event):
            return "❌ 请在切磋所在的群聊中操作"
        turn, must_switch = self.battle_system.next_pvp_actor(match.battle)
        if turn != match.is_player(user_id):
            return f"⏳ 还没轮到你，正在等 {match.name(turn)} 行动"
        if must_switch and not switching:
            return "💀 出战精灵已经倒下，请先发送「精灵切换 序号」换上替补"
        return ""

    async def act_skill(self, event: AstrMessageEvent, match: Match, user_id: str, index: int):
        me = match.is_player(user_id)
        team, active = match.side(me)
        skills = team[active].get("skills") or [STRUGGLE_ID]
        error = self._turn_error(event, match, user_id, switching=False)
        if not error and not 1 <= index <= len(skills):
            error = f"❌ 请输入 1 到 {len(skills)} 的技能序号（如：精灵技能 1）"
        if error:
            return event.plain_result(error)
        action = BattleAction(ActionType.SKILL, team[active].get("instance_id", ""), skill_id=skills[index - 1])
        return await self._act(event, match, action, me)

    async def act_switch(self, event: AstrMessageEvent, match: Match, user_id: str, position: int):
        me = match.is_player(user_id)
        if position <= 0:
            bench = self._bench_lines(match, me)
            return event.plain_result("\n".join(["🔄 可切换的精灵：", *bench]) if bench else "❌ 没有其他可切换的精灵")
        team, active = match.side(me)
        error = self._turn_error(event, match, user_id, switching=True)
        if not error and (position > len(team) or position - 1 == active or team[position - 1]["current_hp"] <= 0):
            error = "❌ 无效的精灵序号，发送「精灵切换」查看可切换列表"
        if error:
            return event.plain_result(error)
        action = BattleAction(ActionType.SWITCH, "", switch_to_id=team[position - 1].get("instance_id", ""))
        return await self._act(event, match, action, me)

    async def _act(self, event: AstrMessageEvent, match: Match, action: BattleAction, me: bool):
        # 从校验到执行没有等待点，双方同时发指令也不会重复行动
        result = self.battle_system.process_pvp_action(match.battle, action, me)
        match.last_action = time.time()
        text = "\n".join(result.messages)
        if result.battle_ended:
            return await self._finish(event, match, {"player": True, "enemy": False}.get(result.winner), text)
        if match.battle.turn_count > MAX_ROUNDS:
            rates = [
                sum(m["current_hp"] / m["max_hp"] for m in match.side(side)[0]) / len(match.side(side)[0])
                for side in (True, False)
            ]
            winner = None if abs(rates[0] - rates[1]) < 0.01 else rates[0] > rates[1]
            return await self._finish(event, match, winner, f"{text}\n\n⏱️ 已满 {MAX_ROUNDS} 回合，按剩余血量判定")
        return self._panel(event, match, text)

    async def surrender(self, event: AstrMessageEvent, match: Match, user_id: str):
        me = match.is_player(user_id)
        return await self._finish(event, match, not me, f"🏳️ {match.name(me)} 认输了")

    async def _finish(self, event: AstrMessageEvent, match: Match, winner: Optional[bool], text: str):
        """结束对局并结算：先移除对局再发奖，避免重复结算"""
        self._drop(match)
        lines = [text, "", LINE]
        if winner is None:
            return self._result(event, "\n".join([*lines, "🤝 平局！不计积分"]))
        win_id, lose_id = match.user(winner), match.user(not winner)
        win_name, lose_name = match.name(winner), match.name(not winner)
        lines.append(f"🏆 {win_name} 获胜！")
        first, second = sorted(match.users)
        if match.battle.turn_count <= 1:
            lines.append("第一回合就结束，不计积分和奖励")
        elif await self.pm.use_daily_quota(first, f"pvp:{second}", 1) < 0:
            lines.append("你们今天已经计过分，本场为友谊赛")
        else:
            rated = await self.plugin.db.async_record_pvp(win_id, lose_id)
            if rated:
                delta, win_score, lose_score = rated
                lines.append(f"📈 {win_name} {win_score}（+{delta}） | {lose_name} {lose_score}（-{delta}）")
            for uid, name, coins in ((win_id, win_name, WIN_COINS), (lose_id, lose_name, LOSE_COINS)):
                if await self.pm.use_daily_quota(uid, "pvp_reward", REWARD_LIMIT) >= 0:
                    await self.pm.add_currency(uid, coins=coins)
                    lines.append(f"💰 {name} 获得 {coins} 金币")
        return self._result(event, "\n".join(lines))
