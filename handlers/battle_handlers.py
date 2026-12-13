"""
战斗相关指令处理器
- 发起野外战斗，以及野外与无尽塔共用的开战、回合与结算
- 正式战斗指令：精灵技能、精灵自动战斗、精灵捕捉、精灵道具、精灵切换；退出战斗由「精灵退出」统一处理
"""

import random
from typing import Dict, List, Optional, Tuple, TYPE_CHECKING

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent

from ..core import tower
from ..core.battle.item_effects import MEDICINE_TYPES, medicine_block_reason
from ..core.battle.constants import TRAINER_EXP_PER_LEVEL
from ..core.forward import KEEP_INLINE
from ..core.formulas import GameFormulas
from ..core.message_tracker import MessageType, get_message_tracker
from .auto_battle import MAX_RUNS, AutoBattle, parse_runs

if TYPE_CHECKING:
    from ..core.battle.models import BattleState
    from ..main import SpiritGamePlugin


ELITE_GIFT = "精英挑战礼包"  # 每天首次战胜首领的奖励


class BattleHandlers:
    """战斗相关指令处理器"""

    def __init__(self, plugin: "SpiritGamePlugin"):
        self.plugin = plugin
        self.config = plugin.game_config
        self.pm = plugin.player_manager
        self.battle_system = plugin.battle_system

        # 活跃战斗 {unified_msg_origin:user_id: BattleState} - 用户级别隔离
        self._active_battles: Dict[str, "BattleState"] = {}
        self.auto = AutoBattle(self)

    def _get_imports(self):
        """延迟导入"""
        from ..core import (
            ActionType,
            BattleAction,
            BattleState,
            BattleType,
            MonsterInstance,
        )
        return MonsterInstance, BattleState, BattleAction, ActionType, BattleType

    async def _send_battle_message(
        self, event: AstrMessageEvent, text: str, recall_previous: bool = True
    ) -> Optional[int]:
        """发送战斗消息并追踪，支持撤回上一条战斗消息"""
        user_id = event.get_sender_id()
        tracker = get_message_tracker()

        if recall_previous:
            await tracker.recall_if_exists(user_id, MessageType.BATTLE, event)

        message_id = await self._send_and_get_id(event, text)

        if message_id:
            tracker.track(
                user_id=user_id,
                message_id=message_id,
                msg_type=MessageType.BATTLE,
                platform=event.get_platform_name(),
                session_id=event.get_group_id() or user_id,
            )

        return message_id

    async def _send_and_get_id(self, event: AstrMessageEvent, text: str) -> Optional[int]:
        """发送文本消息并获取 message_id"""
        try:
            if event.get_platform_name() == "aiocqhttp":
                return await self._send_onebot_text(event, text)
            return None
        except Exception as e:
            logger.debug(f"发送消息失败: {e}")
            return None

    async def _send_onebot_text(self, event: AstrMessageEvent, text: str) -> Optional[int]:
        """OneBot V11 发送文本消息并获取 message_id"""
        try:
            bot = getattr(event, "bot", None)
            if not bot:
                return None

            messages = [{"type": "text", "data": {"text": text}}]
            group_id = event.get_group_id()
            if group_id:
                result = await bot.send_group_msg(group_id=int(group_id), message=messages)
            else:
                user_id = event.get_sender_id()
                result = await bot.send_private_msg(user_id=int(user_id), message=messages)

            if isinstance(result, dict):
                return result.get("message_id")
            return None
        except Exception as e:
            logger.debug(f"OneBot 发送消息失败: {e}")
            return None

    async def recall_battle_message(self, event: AstrMessageEvent, user_id: str) -> bool:
        """撤回战斗消息（战斗结束时调用）"""
        return await get_message_tracker().recall_if_exists(user_id, MessageType.BATTLE, event)

    def get_active_battle(self, umo: str, user_id: str):
        """获取活跃战斗（用户级别隔离）"""
        return self._active_battles.get(f"{umo}:{user_id}")

    def set_active_battle(self, umo: str, battle, user_id: str):
        """设置活跃战斗（用户级别隔离）"""
        self._active_battles[f"{umo}:{user_id}"] = battle

    def clear_active_battle(self, umo: str, user_id: str):
        """清除活跃战斗（用户级别隔离）"""
        self._active_battles.pop(f"{umo}:{user_id}", None)

    def has_active_battle(self, user_id: str) -> bool:
        """玩家在任意会话中是否有进行中的战斗"""
        suffix = f":{user_id}"
        return self.auto.is_busy(user_id) or self.plugin.pvp_handlers.get_match(user_id) is not None or any(
            k.endswith(suffix) and b.is_active for k, b in self._active_battles.items()
        )

    def clear_player_battles(self, user_id: str) -> int:
        """清除指定用户在所有会话中的活跃战斗（供管理后台/运维调用）"""
        suffix = f":{user_id}"
        keys = [k for k in self._active_battles if k.endswith(suffix)]
        for k in keys:
            self._active_battles.pop(k, None)
        return len(keys) + self.plugin.pvp_handlers.clear_player(user_id)

    def clear_all_battles(self) -> int:
        """清除全部活跃战斗"""
        count = len(self._active_battles) + self.plugin.pvp_handlers.clear_all()
        self._active_battles.clear()
        return count

    def _battle_hint_footer(self, prefix: str, battle) -> str:
        catch = f"「{prefix}精灵捕捉 [球名]」捕捉 | " if battle.can_catch else ""
        return (
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"发送「{prefix}精灵技能 <1~4>」放技能 | 「{prefix}精灵自动战斗」打到结束\n"
            f"发送「{prefix}精灵道具 [物品名]」用道具 | 「{prefix}精灵切换 [序号]」换宠\n"
            f"发送{catch}「{prefix}精灵退出」退出战斗"
        )

    async def _require_active_battle(
        self, event: AstrMessageEvent, allow_fainted: bool = False
    ) -> Tuple[Optional[str], Optional[str], Optional[object], Optional[dict], Optional[str]]:
        """校验玩家当前是否处于活跃战斗中"""
        user_id = event.get_sender_id()
        umo = event.unified_msg_origin

        if not await self.pm.player_exists(user_id):
            return user_id, umo, None, None, "❌ 你还不是训练师哦，发送「精灵注册」"

        state, state_data = await self.plugin.db.async_get_game_state(user_id)
        battle = self.get_active_battle(umo, user_id)
        if state != "battling" or not battle or not battle.is_active:
            if state == "battling":
                await self.plugin.db.async_clear_game_state(user_id)
            return user_id, umo, None, None, "❌ 你当前没有在战斗中，可发送「精灵爬塔」或「精灵历练」遇敌"

        if not battle.player_monster:
            self.clear_active_battle(umo, user_id)
            await self.plugin.db.async_clear_game_state(user_id)
            return user_id, umo, None, None, "❌ 战斗数据异常，已重置战斗状态"

        if not allow_fainted and battle.player_monster.get("current_hp", 0) <= 0:
            return user_id, umo, None, None, "💀 出战精灵已经倒下，请先发送「精灵切换 序号」换上其他精灵"

        return user_id, umo, battle, state_data, None

    async def ready_team(self, event: AstrMessageEvent, player: Optional[dict]):
        """开战前的检查，返回 (队伍, 回复)；回复不为空时说明现在不能开战"""
        if not player:
            return None, event.plain_result("❌ 你还不是训练师哦，发送「精灵注册」")
        user_id = event.get_sender_id()
        if self.plugin.pvp_handlers.get_match(user_id):
            return None, event.plain_result("🤺 你正在和玩家切磋，发送「精灵切磋」查看局面")

        battle = self.get_active_battle(event.unified_msg_origin, user_id)
        if battle and battle.is_active:
            return None, self.panel(
                event,
                f"⚔️ 你正在战斗中！\n\n"
                f"{self.battle_system.get_battle_status_text(battle)}\n\n"
                f"{self.battle_system.get_skill_menu_text(battle)}\n\n"
                f"{self._battle_hint_footer(self.plugin.get_command_prefix(event), battle)}"
            )
        if self.has_active_battle(user_id):
            return None, event.plain_result("⚔️ 你在其他会话中还有未结束的战斗，可发送「精灵退出」结束它")

        team = await self.pm.get_team(user_id)
        if not team:
            return None, event.plain_result("❌ 队伍为空！\n发送「精灵上阵 序号」来组建队伍")
        if not any(m.get("current_hp", 0) > 0 for m in team):
            return None, event.plain_result("❌ 队伍中没有可战斗的精灵！\n发送「精灵治疗」恢复精灵")
        return team, None

    async def cmd_battle(self, event: AstrMessageEvent, *options: str):
        """
        历练场：对手与队伍等级相近，经验多于爬塔；可指定属性，填次数则自动连打
        指令: 精灵历练 [属性] [次数]
        """
        user_id = event.get_sender_id()
        type_id, runs = "", 0
        for option in filter(None, (str(o or "").strip() for o in options)):
            found, count = self._find_type(option), parse_runs(option)
            if not found and not count:
                names = "、".join(t.get("name", tid) for tid, t in self.config.types.items())
                yield event.plain_result(
                    f"❌ 用法：精灵历练 [属性] [次数]，如「精灵历练 火」「精灵历练 火 5」\n"
                    f"属性：{names}\n次数：1~{MAX_RUNS}，自动连打"
                )
                return
            type_id, runs = found or type_id, count or runs

        team, reply = await self.ready_team(event, await self.pm.get_player(user_id))
        if reply:
            yield reply
            return
        if not self.config.monsters:
            yield event.plain_result("❌ 没有配置精灵数据")
            return

        async def begin(team: List[Dict]):
            return await self._begin_training(user_id, team, type_id)

        if runs:
            title = "历练场" + (f"（{self._type_name(type_id)}）" if type_id else "")
            async for resp in self.auto.run_many(event, user_id, title, runs, begin):
                yield resp
            return
        started = await begin(team)
        if isinstance(started, str):
            yield event.plain_result(started)
            return
        async for resp in self.start_battle(event, user_id, *started):
            yield resp

    async def _begin_training(self, user_id: str, team: List[Dict], type_id: str):
        """扣除体力并生成一场历练战斗；不能开战时返回原因"""
        MonsterInstance, _, _, _, _ = self._get_imports()
        levels = tower.training_levels(self.config, team, type_id)
        if not levels:
            span = tower.type_levels(self.config, type_id)
            where = f"它们出现在 Lv.{span[0]}~{span[1]}" if span else "野外没有这种精灵"
            return f"❌ 以队伍现在的等级遇不到 {self._type_name(type_id)} 属性的精灵，{where}"
        cost = self.plugin.train_stamina_cost
        if not await self.pm.consume_stamina(user_id, cost):
            current, _ = await self.pm.get_stamina(user_id)
            return f"❌ 体力不足！历练一场需要 ⚡{cost}，当前 ⚡{current}"
        level = random.choice(levels)
        template = tower.roll_wild(self.config, level, await self.pm.get_rare_multiplier(user_id), type_id)
        wild = MonsterInstance.from_template(template=template, level=level, config_manager=self.config)
        return self.battle_system.create_wild_battle(user_id, team, wild.to_dict()), "⚔️ 历练场 · 战斗开始！", {}

    def _type_name(self, type_id: str) -> str:
        t = self.config.types.get(type_id) or {}
        return f"{t.get('icon', '')}{t.get('name', type_id)}"

    def _find_type(self, text: str) -> str:
        """按名称查找属性，如「火」「火属性」「fire」"""
        text = text.removesuffix("属性").removesuffix("系")
        return next((tid for tid, t in self.config.types.items() if text in (tid, t.get("name"), t.get("icon"))), "")

    def panel(self, event: AstrMessageEvent, text: str):
        """战斗操作面板：每回合都要看，始终直接展示，不转合并转发"""
        result = event.plain_result(text)
        setattr(result, KEEP_INLINE, True)
        return result

    async def start_battle(self, event: AstrMessageEvent, user_id: str, battle, title: str, state_data: dict = None):
        """登记一场新战斗并发送开战面板；state_data 随战斗保存，无尽塔用它记录层数"""
        await self.prepare(user_id, battle)
        await self.register(event, user_id, battle, state_data)
        async for resp in self.send_battle_start(event, battle, title):
            yield resp

    async def prepare(self, user_id: str, battle) -> None:
        """开战前的准备：带上幸运加成；队首已倒下时由第一只存活的精灵出战"""
        battle.luck = await self.pm.get_luck(user_id)
        battle.player_active_index = next(
            (i for i, m in enumerate(battle.player_team) if m.get("current_hp", 0) > 0), 0
        )

    async def register(self, event: AstrMessageEvent, user_id: str, battle, state_data: dict = None) -> None:
        """登记为进行中的战斗，等待玩家操作"""
        await self.plugin.db.async_set_game_state(user_id, "battling", state_data or {})
        self.set_active_battle(event.unified_msg_origin, battle, user_id)

    async def send_battle_start(self, event: AstrMessageEvent, battle, title: str):
        """发送开战面板"""
        battle_start_text = (
            f"{title}\n\n"
            f"{self.battle_system.get_battle_status_text(battle)}\n\n"
            f"{self.battle_system.get_skill_menu_text(battle)}\n\n"
            f"{self._battle_hint_footer(self.plugin.get_command_prefix(event), battle)}"
        )

        message_id = await self._send_battle_message(event, battle_start_text, recall_previous=False)
        if message_id is None:
            yield self.panel(event, battle_start_text)

    # ==================== 正式战斗指令 ====================

    async def cmd_battle_skill(self, event: AstrMessageEvent, skill_index: int = 0):
        """
        释放精灵技能
        指令: 精灵技能 <1~4>
        """
        match = self.plugin.pvp_handlers.get_match(event.get_sender_id())
        if match:
            yield await self.plugin.pvp_handlers.act_skill(event, match, event.get_sender_id(), skill_index)
            return

        _, _, BattleAction, ActionType, _ = self._get_imports()
        user_id, umo, battle, state_data, err = await self._require_active_battle(event)
        if err:
            yield event.plain_result(err)
            return

        player_monster = battle.player_monster
        skills = player_monster.get("skills", [])
        if not skills:
            yield event.plain_result("❌ 当前出战精灵没有可用技能")
            return

        if skill_index < 1 or skill_index > len(skills):
            skill_menu = self.battle_system.get_skill_menu_text(battle)
            yield event.plain_result(
                f"❌ 请输入 1 到 {len(skills)} 的技能序号（如：精灵技能 1），或发送「精灵自动战斗」\n\n{skill_menu}"
            )
            return

        battle_action = BattleAction(
            action_type=ActionType.SKILL,
            actor_id=player_monster.get("instance_id", ""),
            skill_id=skills[skill_index - 1],
        )
        async for resp in self._execute_turn(event, user_id, umo, battle, battle_action, state_data):
            yield resp

    async def cmd_auto_battle(self, event: AstrMessageEvent):
        """
        由程序出招，把当前战斗打到结束；爬塔与历练场通用
        指令: 精灵自动战斗
        """
        if self.plugin.pvp_handlers.get_match(event.get_sender_id()):
            yield event.plain_result("❌ 切磋中不能自动战斗，请发送「精灵技能 <1~4>」")
            return
        user_id, umo, battle, state_data, err = await self._require_active_battle(event, allow_fainted=True)
        if err:
            yield event.plain_result(err)
            return
        async for resp in self.auto.finish(event, user_id, umo, battle, state_data):
            yield resp

    async def cmd_battle_catch(self, event: AstrMessageEvent, ball_name: str = ""):
        """
        捕捉野生精灵
        指令: 精灵捕捉 [精灵球名]
        """
        if self.plugin.pvp_handlers.get_match(event.get_sender_id()):
            yield event.plain_result("❌ 切磋中不能捕捉精灵")
            return

        _, _, BattleAction, ActionType, _ = self._get_imports()
        user_id, umo, battle, state_data, err = await self._require_active_battle(event)
        if err:
            yield event.plain_result(err)
            return

        if not battle.can_catch:
            yield event.plain_result("❌ 这场战斗无法捕捉精灵！")
            return

        inventory = await self.pm.get_inventory(user_id)
        items_config = self.config.items
        available_balls = []
        for item_id, count in inventory.items():
            if count > 0:
                item_config = items_config.get(item_id, {})
                if item_config.get("type") == "capture":
                    capture_rate = item_config.get("effect", {}).get("capture_rate", 1.0)
                    available_balls.append(
                        {
                            "id": item_id,
                            "name": item_config.get("name", item_id),
                            "count": count,
                            "capture_rate": capture_rate,
                        }
                    )

        available_balls.sort(key=lambda x: x["capture_rate"])
        if not available_balls:
            yield event.plain_result("❌ 你没有任何精灵球！请先发送「精灵商店 精灵球」购买。")
            return

        ball_name = (ball_name or "").strip()
        if not ball_name:
            enemy_monster = battle.enemy_monster
            enemy_name = (
                enemy_monster.get("nickname") or enemy_monster.get("name", "???")
                if enemy_monster
                else "???"
            )
            enemy_rarity = enemy_monster.get("rarity", 3) if enemy_monster else 3
            rarity_stars = "⭐" * enemy_rarity

            current_hp = enemy_monster.get("current_hp", 1) if enemy_monster else 1
            max_hp = enemy_monster.get("stats", {}).get("hp", 1) if enemy_monster else 1
            hp_percent = current_hp / max_hp if max_hp > 0 else 1.0
            hp_bar = "█" * int(hp_percent * 10) + "░" * (10 - int(hp_percent * 10))

            base_rate = self.config.catch_config.get("rarity_catch_rates", {}).get(str(enemy_rarity), 0.5)
            hp_modifier = self.battle_system.get_catch_hp_modifier(enemy_monster or {})
            buff = await self.pm.get_catch_multiplier(user_id)

            lines = [
                f"🎯 捕捉目标: {enemy_name} {rarity_stars}",
                f"❤️ 血量: [{hp_bar}] {current_hp}/{max_hp} ({hp_percent * 100:.0f}%)",
                f"📊 基础捕捉率: {base_rate * 100:.0f}% | 血量加成: ×{hp_modifier:.2f}",
                "━━━━━━━━━━━━━━━━━━",
                "📦 可用精灵球：",
            ]

            for ball in available_balls:
                chance = self.battle_system.get_catch_chance(battle, ball["id"], buff)
                lines.append(f"  • {ball['name']} ×{ball['count']} (≈{chance * 100:.0f}%)")

            lines.append("━━━━━━━━━━━━━━━━━━")
            lines.append("💡 使用方法: 精灵捕捉 <精灵球名>")
            lines.append("   例如: 精灵捕捉 高级精灵球")
            yield event.plain_result("\n".join(lines))
            return

        selected_ball = None
        for ball in available_balls:
            if ball["name"] == ball_name or ball["id"] == ball_name:
                selected_ball = ball
                break

        if not selected_ball:
            yield event.plain_result(f"❌ 你没有 {ball_name}，或它不是精灵球！")
            return

        battle_action = BattleAction(
            action_type=ActionType.CATCH,
            actor_id="",
            ball_id=selected_ball["id"],
        )
        async for resp in self._execute_turn(event, user_id, umo, battle, battle_action, state_data):
            yield resp

    @staticmethod
    def _usable_in_battle(item: dict) -> bool:
        return item.get("type") in MEDICINE_TYPES or bool((item.get("effect") or {}).get("battle_buff"))

    async def cmd_battle_item(self, event: AstrMessageEvent, item_name: str = ""):
        """
        在战斗中使用道具
        指令: 精灵道具 [物品名]
        """
        if self.plugin.pvp_handlers.get_match(event.get_sender_id()):
            yield event.plain_result("❌ 切磋中不能使用道具")
            return

        _, _, BattleAction, ActionType, _ = self._get_imports()
        user_id, umo, battle, state_data, err = await self._require_active_battle(event)
        if err:
            yield event.plain_result(err)
            return

        item_name = (item_name or "").strip()
        if not item_name:
            inventory = await self.pm.get_inventory(user_id)
            usable_items = []
            for item_id, count in inventory.items():
                if count <= 0:
                    continue
                item = self.config.get_item("items", item_id)
                if item and self._usable_in_battle(item):
                    usable_items.append((item, count))

            if not usable_items:
                yield event.plain_result("❌ 你没有可在战斗中使用的道具")
                return

            lines = ["🎒 可在战斗中使用的道具：", "━━━━━━━━━━━━━━━━━━━━"]
            for item, count in usable_items:
                lines.append(f"• {item['name']} x{count}")
            lines.append("\n💡 发送「精灵道具 物品名」使用道具")
            yield event.plain_result("\n".join(lines))
            return

        item = self.config.get_item("items", item_name)
        if not item:
            for k, v in self.config.items.items():
                if item_name in k or item_name in v.get("name", ""):
                    item = v
                    break

        if not item:
            yield event.plain_result(f"❌ 找不到道具: {item_name}")
            return

        if not await self.pm.has_item(user_id, item["id"]):
            yield event.plain_result(f"❌ 你没有 {item['name']}")
            return

        if not self._usable_in_battle(item):
            yield event.plain_result(f"❌ {item['name']} 不能在战斗中使用")
            return

        # 药品无效时不消耗道具和回合
        if item.get("type") in MEDICINE_TYPES:
            reason = medicine_block_reason(battle.player_monster, item)
            if reason:
                yield event.plain_result(f"❌ {reason}")
                return

        if not await self.pm.use_item(user_id, item["id"]):
            yield event.plain_result(f"❌ 你没有 {item['name']}")
            return
        battle_action = BattleAction(
            action_type=ActionType.ITEM,
            actor_id=battle.player_monster.get("instance_id", ""),
            item_id=item["id"],
        )
        async for resp in self._execute_turn(event, user_id, umo, battle, battle_action, state_data):
            yield resp

    async def cmd_battle_switch(self, event: AstrMessageEvent, position: int = 0):
        """
        在战斗中切换出战精灵
        指令: 精灵切换 [序号]
        """
        match = self.plugin.pvp_handlers.get_match(event.get_sender_id())
        if match:
            yield await self.plugin.pvp_handlers.act_switch(event, match, event.get_sender_id(), position)
            return

        _, _, BattleAction, ActionType, _ = self._get_imports()
        user_id, umo, battle, state_data, err = await self._require_active_battle(event, allow_fainted=True)
        if err:
            yield event.plain_result(err)
            return

        available = battle.get_player_available_monsters()
        if position <= 0:
            lines = ["🔄 可切换的精灵："]
            has_other = False
            for idx, m in available:
                if idx != battle.player_active_index:
                    has_other = True
                    name = m.get("nickname") or m.get("name", "???")
                    hp = m.get("current_hp", 0)
                    max_hp = m.get("max_hp", 1)
                    lines.append(f"{idx + 1}. {name} HP:{hp}/{max_hp}")
            if not has_other:
                yield event.plain_result("❌ 队伍中没有其他可切换的存活精灵")
                return
            lines.append("💡 发送「精灵切换 序号」切换，如：精灵切换 2")
            yield event.plain_result("\n".join(lines))
            return

        switch_idx = position - 1
        battle_action = None
        for idx, m in available:
            if idx == switch_idx:
                if idx == battle.player_active_index:
                    yield event.plain_result("❌ 该精灵已经在场上战斗中了")
                    return
                battle_action = BattleAction(
                    action_type=ActionType.SWITCH,
                    actor_id=battle.player_monster.get("instance_id", ""),
                    switch_to_id=m.get("instance_id", ""),
                )
                break

        if not battle_action:
            yield event.plain_result("❌ 无效的精灵序号，发送「精灵切换」查看可切换列表")
            return

        async for resp in self._execute_turn(event, user_id, umo, battle, battle_action, state_data):
            yield resp

    async def cmd_exit(self, event: AstrMessageEvent):
        """
        退出当前战斗（必定成功）；切磋中视为认输
        指令: 精灵退出
        """
        user_id = event.get_sender_id()
        match = self.plugin.pvp_handlers.get_match(user_id)
        if match:
            yield await self.plugin.pvp_handlers.surrender(event, match, user_id)
            return
        state, state_data = await self.plugin.db.async_get_game_state(user_id)
        if not state and not self.has_active_battle(user_id):
            yield event.plain_result("❌ 你当前没有在战斗中")
            return
        self.clear_player_battles(user_id)
        await self.plugin.db.async_clear_game_state(user_id)
        await self.recall_battle_message(event, user_id)
        floor = (state_data or {}).get("tower_floor")
        yield event.plain_result("🏃 已退出当前战斗" + (f"，第 {floor} 层挑战结束" if floor else ""))

    # ==================== 回合执行与结算 ====================

    async def _execute_turn(self, event, user_id, umo, battle, battle_action, state_data):
        """执行单个战斗回合并更新状态"""
        turn_result = await self.battle_system.process_turn(battle, battle_action)
        turn_messages = "\n".join(turn_result.messages)

        if turn_result.battle_ended:
            lines = await self.settle(user_id, umo, battle, turn_result, state_data)
            await self.recall_battle_message(event, user_id)
            yield event.plain_result(f"{turn_messages}\n\n" + "\n".join(lines))
            return

        await self.save_team(battle)

        # 检查是否需要换精灵
        if turn_result.player_monster_fainted:
            available = battle.get_player_available_monsters()
            if available:
                lines = [f"{turn_messages}\n", "💀 你的精灵倒下了！请选择下一只："]
                for idx, m in available:
                    name = m.get("nickname") or m.get("name", "???")
                    hp = m.get("current_hp", 0)
                    max_hp = m.get("max_hp", 1)
                    lines.append(f"{idx + 1}. {name} HP:{hp}/{max_hp}")
                lines.append("💡 发送「精灵切换 序号」切换精灵")
                yield event.plain_result("\n".join(lines))
                return

        battle_text = self.battle_system.get_battle_status_text(battle)
        skill_menu = self.battle_system.get_skill_menu_text(battle)
        battle_status_text = f"{turn_messages}\n\n{battle_text}\n\n{skill_menu}"

        message_id = await self._send_battle_message(event, battle_status_text, recall_previous=True)
        if message_id is None:
            yield self.panel(event, battle_status_text)

    async def save_team(self, battle) -> None:
        """把战斗中的血量与状态写回存档"""
        for m_data in battle.player_team:
            await self.pm.update_monster_from_dict(m_data.get("instance_id", ""), m_data)

    async def settle(self, user_id: str, umo: str, battle, turn_result, state_data: dict) -> List[str]:
        """战斗结束：清除战斗状态、保存队伍并发放奖励，返回结果文本"""
        self.clear_active_battle(umo, user_id)
        await self.plugin.db.async_clear_game_state(user_id)
        floor = (state_data or {}).get("tower_floor", 0)
        await self.save_team(battle)

        if turn_result.winner == "catch":
            lines = await self._settle_catch(user_id, turn_result.caught_monster)
        elif turn_result.winner == "player":
            lines = await self._settle_win(user_id, battle, floor)
        else:
            await self.pm.record_battle(user_id, is_win=False)
            lines = [f"💀 第 {floor} 层挑战失败..." if floor else "💀 战斗失败...", "发送「精灵治疗」恢复精灵"]
            if floor:
                lines.append(self._training_hint(battle))
        if floor and turn_result.winner in ("catch", "player"):
            lines += await self.plugin.tower_handlers.settle(user_id, floor)
        return lines

    def _training_hint(self, battle) -> str:
        """爬塔失败后的建议：去历练场抓克制对手的精灵，或先练级"""
        types, foe = self.config.types, battle.enemy_team[0].get("types", [])
        power = {t: GameFormulas.get_type_effectiveness(t, foe, types) for t in types}
        good = sorted((t for t in types if power[t] > 1), key=lambda t: -power[t])  # 最有效的排在前面
        if not good:
            return "💡 发送「精灵历练」练级后再来"
        hint = f"💡 对手害怕 {'、'.join(map(self._type_name, good))} 属性的技能，"
        meet = next((t for t in good if tower.training_levels(self.config, battle.player_team, t)), "")
        if not meet:
            return hint + "先发送「精灵历练」练级，再去抓对应的精灵"
        return hint + f"发送「精灵历练 {types[meet].get('name', meet)}」可以遇到并捕捉，也能练级"

    async def _settle_catch(self, user_id: str, caught: dict) -> list:
        """收下捕捉到的精灵，返回结果文本"""
        MonsterInstance, _, _, _, _ = self._get_imports()
        # 高层对手的额外属性不随捕捉带走
        monster = MonsterInstance.from_dict(caught, self.config)
        monster.recalculate_stats(self.config)
        name = monster.get_display_name()
        if not await self.pm.add_monster(user_id, monster):
            return [f"⚠️ 精灵背包已满（上限 {self.pm.MAX_MONSTER_CAPACITY} 只），{name} 遗憾地离开了…"]
        return [
            "🎉 捕捉成功！",
            "━━━━━━━━━━━━━━━━━━━━",
            f"✨ {name} {'⭐' * monster.rarity} 成为了你的伙伴！",
            "💡 发送「精灵背包」查看你的精灵",
        ]

    async def _settle_win(self, user_id: str, battle, floor: int) -> list:
        """发放战胜奖励，返回结果文本"""
        is_boss = bool(battle.boss_id)
        exp_times = coin_times = trainer_times = 1 if is_boss else tower.REWARD_MULTIPLIER
        if not floor:
            exp_times, coin_times = tower.TRAINING_EXP, tower.TRAINING_COINS
        exp_rate = self.plugin.exp_multiplier * await self.pm.get_buff_multiplier(user_id, "exp_rate")
        coin_rate = self.plugin.coin_multiplier * await self.pm.get_buff_multiplier(user_id, "coin_rate")
        exp_gained = int(battle.exp_gained * exp_times * exp_rate)
        coins_gained = int(battle.coins_gained * coin_times * coin_rate)
        # 训练师经验：按对手等级获得
        foe_levels = sum(e.get("level", 1) for e in battle.enemy_team)
        trainer_exp = int(foe_levels * TRAINER_EXP_PER_LEVEL * trainer_times * exp_rate)
        trainer = await self.pm.add_exp(user_id, trainer_exp)
        extra = [trainer["text"]] if trainer.get("leveled_up") else []

        # 首领：首次击败发放首通奖励，掉落每天每个首领结算一次
        if is_boss:
            record = await self.pm.record_boss_clear(user_id, battle.boss_id)
            if record.get("is_first_clear"):
                first = battle.boss_config.get("rewards") or {}
                exp_gained += int(first.get("exp") or 0)
                coins_gained += int(first.get("coins") or 0)
                diamonds = int(first.get("diamonds") or 0)
                await self.pm.add_currency(user_id, diamonds=diamonds)
                extra.append(f"🎖️ 首次击败，已计入首通奖励（💎{diamonds} 钻石）")
            drops = battle.items_dropped
            if await self.pm.use_daily_quota(user_id, f"boss:{battle.boss_id}", 1) < 0:
                drops = []
                extra.append("📦 今天已领取过该首领的掉落，明天再来吧")
            elif self.config.get_item("items", ELITE_GIFT) and \
                    await self.pm.use_daily_quota(user_id, "elite_gift", 1) >= 0:
                drops = [*drops, {"item_id": ELITE_GIFT, "amount": 1}]
            for drop in drops:
                item = self.config.get_item("items", drop["item_id"])
                if item:
                    await self.pm.add_item(user_id, drop["item_id"], drop["amount"])
                    extra.append(f"📦 掉落 {item['name']} x{drop['amount']}")

        if not floor:
            for item_id, amount in tower.roll_training_loot(self.config):
                await self.pm.add_item(user_id, item_id, amount)
                extra.append(f"📦 掉落 {self.config.get_item('items', item_id).get('name', item_id)} x{amount}")

        battle.exp_gained = exp_gained
        await self.pm.add_currency(user_id, coins=coins_gained)
        await self.pm.record_battle(user_id, is_win=True)
        level_ups, battle.notes = await self.grant_monster_exp(await self.pm.get_team(user_id), exp_gained)
        return [
            "🏆 战斗胜利！",
            "━━━━━━━━━━━━━━━━━━━━",
            f"获得 ✨{exp_gained} 精灵经验、🎓{trainer_exp} 训练师经验",
            f"获得 💰{coins_gained} 金币",
            *extra,
            *level_ups,
            *battle.notes,
        ]

    async def grant_monster_exp(self, team: list, total_exp: int) -> Tuple[List[str], List[str]]:
        """把经验平分给队伍中的精灵（含倒下的）并存档，返回 (升级提示, 新技能与进化提示)"""
        MonsterInstance, _, _, _, _ = self._get_imports()
        level_ups, notes = [], []
        for m_data in team:
            monster = MonsterInstance.from_dict(m_data, self.config)
            result = monster.add_exp(total_exp // len(team), self.config)
            if result["leveled_up"]:
                level_ups.append(f"🎉 {monster.get_display_name()} 升到了 Lv.{monster.level}！")
                notes.extend(monster.describe_new_skills(result, self.config))
                if result["can_evolve"]:
                    notes.append(f"✨ {monster.get_display_name()} 可以进化了！发送「精灵进化」查看")
            await self.pm.update_monster(monster)
        return level_ups, notes
