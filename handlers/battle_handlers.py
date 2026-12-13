"""
战斗相关指令处理器
- 快速野外战斗、探索触发战斗
- 正式战斗指令：精灵技能、精灵捕捉、精灵道具、精灵切换；退出战斗由「精灵退出」统一处理
"""

import random
from typing import Dict, Optional, Tuple, TYPE_CHECKING

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent

from ..core.battle.item_effects import MEDICINE_TYPES, medicine_block_reason
from ..core.battle.constants import TRAINER_EXP_PER_LEVEL
from ..core.forward import KEEP_INLINE
from ..core.message_tracker import MessageType, get_message_tracker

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
        self.world_manager = plugin.world_manager

        # 活跃战斗 {unified_msg_origin:user_id: BattleState} - 用户级别隔离
        self._active_battles: Dict[str, "BattleState"] = {}
        self.explore_handlers = None  # 稍后注入，用于复用地图渲染

    def set_explore_handlers(self, explore_handlers):
        """注入探索处理器（避免循环引用）"""
        self.explore_handlers = explore_handlers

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

    async def _recall_map_message(self, event: AstrMessageEvent, user_id: str) -> bool:
        """撤回地图消息（进入战斗时调用）"""
        return await get_message_tracker().recall_if_exists(user_id, MessageType.MAP, event)

    async def _recall_battle_message(self, event: AstrMessageEvent, user_id: str) -> bool:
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
        return self.plugin.pvp_handlers.get_match(user_id) is not None or any(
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
        if battle.battle_type.value == "tower":
            return (
                "━━━━━━━━━━━━━━━━━━━━\n"
                f"发送「{prefix}精灵技能 <1~4>」放技能 | 「{prefix}精灵切换 [序号]」换宠 | 「{prefix}精灵退出」放弃挑战"
            )
        return (
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"发送「{prefix}精灵技能 <1~4>」放技能 | 「{prefix}精灵道具 [物品名]」用道具\n"
            f"发送「{prefix}精灵捕捉 [球名]」捕捉 | 「{prefix}精灵切换 [序号]」换宠 | 「{prefix}精灵退出」退出战斗"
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
            return user_id, umo, None, None, "❌ 你当前没有在战斗中，可发送「精灵战斗」或「精灵探索」遇敌"

        if not battle.player_monster:
            self.clear_active_battle(umo, user_id)
            await self.plugin.db.async_clear_game_state(user_id)
            return user_id, umo, None, None, "❌ 战斗数据异常，已重置战斗状态"

        if not allow_fainted and battle.player_monster.get("current_hp", 0) <= 0:
            return user_id, umo, None, None, "💀 出战精灵已经倒下，请先发送「精灵切换 序号」换上其他精灵"

        return user_id, umo, battle, state_data, None

    async def cmd_battle(self, event: AstrMessageEvent):
        """
        快速野外战斗
        指令: 精灵战斗
        """
        MonsterInstance, _, _, _, _ = self._get_imports()

        user_id = event.get_sender_id()
        umo = event.unified_msg_origin
        prefix = self.plugin.get_command_prefix(event)

        player = await self.pm.get_player(user_id)
        if not player:
            yield event.plain_result("❌ 你还不是训练师哦，发送「精灵注册」")
            return

        if self.plugin.pvp_handlers.get_match(user_id):
            yield event.plain_result("🤺 你正在和玩家切磋，发送「精灵切磋」查看局面")
            return

        # 检查是否已在战斗中
        battle = self.get_active_battle(umo, user_id)
        if battle and battle.is_active:
            battle_text = self.battle_system.get_battle_status_text(battle)
            skill_menu = self.battle_system.get_skill_menu_text(battle)
            yield self.panel(
                event,
                f"⚔️ 你正在战斗中！\n\n"
                f"{battle_text}\n\n"
                f"{skill_menu}\n\n"
                f"{self._battle_hint_footer(prefix, battle)}"
            )
            return

        if self.has_active_battle(user_id):
            yield event.plain_result("⚔️ 你在其他会话中还有未结束的战斗，可发送「精灵退出」结束它")
            return

        # 检查是否正在探索中
        if self.world_manager.get_active_map(user_id):
            yield event.plain_result(
                "🗺️ 你当前正在区域探索中，请先完成探索或发送「精灵退出」后再发起快速战斗"
            )
            return

        # 检查队伍
        team = await self.pm.get_team(user_id)
        if not team:
            yield event.plain_result(
                "❌ 队伍为空！\n"
                "发送「精灵上阵 序号」来组建队伍"
            )
            return

        available = [m for m in team if m.get("current_hp", 0) > 0]
        if not available:
            yield event.plain_result(
                "❌ 队伍中没有可战斗的精灵！\n"
                "发送「精灵治疗」恢复精灵"
            )
            return

        stamina_cost = self.plugin.battle_stamina_cost
        if player["stamina"] < stamina_cost:
            yield event.plain_result(
                f"❌ 体力不足！\n"
                f"当前体力: {player['stamina']}/{player.get('max_stamina', self.plugin.max_stamina)}\n"
                f"快速战斗需要 {stamina_cost} 体力"
            )
            return

        monsters = self.config.monsters
        if not monsters:
            yield event.plain_result("❌ 没有配置精灵数据")
            return

        if not await self.pm.consume_stamina(user_id, stamina_cost):
            yield event.plain_result("❌ 体力不足！")
            return

        # 从已解锁区域的野生精灵中抽取，高星更少见；低等级时不会遇到更强的对手
        pool = self._wild_pool(
            await self.pm.get_unlocked_regions(user_id), await self.pm.get_rare_multiplier(user_id)
        ) or {k: 1 for k in monsters}
        template = monsters[random.choices(list(pool), weights=list(pool.values()))[0]]

        avg_level = sum(m.get("level", 1) for m in available) // len(available)
        wild_level = max(1, avg_level + (random.randint(-3, 0) if avg_level < 15 else random.randint(-3, 3)))

        wild_monster = MonsterInstance.from_template(
            template=template,
            level=wild_level,
            config_manager=self.config,
        )

        # 写入数据库战斗状态
        await self.plugin.db.async_set_game_state(
            user_id,
            "battling",
            {
                "monster_data": wild_monster.to_dict(),
                "weather": "clear",
                "is_boss": False,
                "boss_id": "",
                "from_explore": False,
            },
        )

        async for resp in self.start_battle_from_state(event, user_id):
            yield resp

    # 快速战斗中高星精灵的出现权重系数
    RARITY_WEIGHTS = {4: 0.5, 5: 0.2}

    def _wild_pool(self, regions: Dict[str, dict], rare_bonus: float = 1.0) -> Dict[str, float]:
        """汇总各区域的野生精灵及其权重"""
        pool: Dict[str, float] = {}
        for region in regions.values():
            for wild in region.get("wild_monsters") or []:
                template = self.config.get_item("monsters", wild.get("monster_id", ""))
                if template:
                    rarity = template.get("rarity", 3)
                    weight = wild.get("weight", 50) * self.RARITY_WEIGHTS.get(rarity, 1)
                    pool[template["id"]] = pool.get(template["id"], 0) + weight * (rare_bonus if rarity >= 4 else 1)
        return pool

    def panel(self, event: AstrMessageEvent, text: str):
        """战斗操作面板：每回合都要看，始终直接展示，不转合并转发"""
        result = event.plain_result(text)
        setattr(result, KEEP_INLINE, True)
        return result

    async def start_battle_from_state(self, event: AstrMessageEvent, user_id: str):
        """从数据库状态启动战斗（由快速战斗或探索触发）"""
        state, state_data = await self.plugin.db.async_get_game_state(user_id)
        if state != "battling" or not state_data:
            yield event.plain_result("❌ 战斗状态异常")
            return

        umo = event.unified_msg_origin
        team = await self.pm.get_team(user_id)
        if not team:
            await self.plugin.db.async_clear_game_state(user_id)
            yield event.plain_result("❌ 队伍为空，无法开始战斗")
            return

        monster_data = state_data.get("monster_data", {})
        weather = state_data.get("weather", "clear")
        is_boss = state_data.get("is_boss", False)
        boss_id = state_data.get("boss_id", "")

        if is_boss:
            battle = self.battle_system.create_boss_battle(
                player_id=user_id,
                player_team=team,
                boss_id=boss_id,
                weather=weather,
            )
        else:
            battle = self.battle_system.create_wild_battle(
                player_id=user_id,
                player_team=team,
                wild_monster=monster_data,
                weather=weather,
            )

        if not battle:
            await self.plugin.db.async_clear_game_state(user_id)
            yield event.plain_result("❌ 创建战斗失败")
            return

        battle.luck = await self.pm.get_luck(user_id)

        # 如果队首已倒下，自动切换到第一只存活精灵
        for idx, m in enumerate(battle.player_team):
            if m.get("current_hp", 0) > 0:
                battle.player_active_index = idx
                break

        # 探索中获得的祝福在下一场战斗生效
        blessing_text = ""
        exp_map = self.world_manager.get_active_map(user_id)
        if exp_map and exp_map.next_battle_buff:
            buff, exp_map.next_battle_buff = exp_map.next_battle_buff, {}
            for m in battle.player_team:
                for stat in ("attack", "sp_attack"):
                    m[f"_buff_{stat}"] = buff["percent"]
                    m[f"_buff_{stat}_turns"] = buff["turns"]
            blessing_text = f"💪 力量祝福生效：攻击、特攻提升 {buff['percent']}%（{buff['turns']} 回合）\n"

        self.set_active_battle(umo, battle, user_id)

        if state_data.get("from_explore"):
            await self._recall_map_message(event, user_id)

        title = "👹 BOSS战！" if is_boss else "⚔️ 战斗开始！"
        async for resp in self.send_battle_start(event, battle, f"{title}\n{blessing_text}".rstrip("\n")):
            yield resp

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
                f"❌ 请输入 1 到 {len(skills)} 的技能序号（如：精灵技能 1）\n\n{skill_menu}"
            )
            return

        battle_action = BattleAction(
            action_type=ActionType.SKILL,
            actor_id=player_monster.get("instance_id", ""),
            skill_id=skills[skill_index - 1],
        )
        async for resp in self._execute_turn(event, user_id, umo, battle, battle_action, state_data):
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

        _, _, BattleAction, ActionType, BattleType = self._get_imports()
        user_id, umo, battle, state_data, err = await self._require_active_battle(event)
        if err:
            yield event.plain_result(err)
            return
        if battle.battle_type == BattleType.TOWER:
            yield event.plain_result("❌ 无尽塔内不能使用道具")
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

    async def exit_battle(self, event: AstrMessageEvent, user_id: str, state_data: dict):
        """退出当前战斗（必定成功，由「精灵退出」调用）；探索中触发的战斗退出后回到地图"""
        self.clear_player_battles(user_id)
        await self._recall_battle_message(event, user_id)

        # 战斗前在探索且地图仍在，则回到地图，否则清空状态
        in_map = self.world_manager.get_active_map(user_id) is not None
        if in_map:
            prefix = self.plugin.get_command_prefix(event)
            yield event.plain_result(
                f"🏃 已退出当前战斗，回到探索地图\n再次发送「{prefix}精灵退出」可结算并离开地图"
            )
        else:
            yield event.plain_result("🏃 已退出当前战斗")

        async for resp in self._restore_after_battle(event, user_id, state_data, in_map):
            yield resp

    # ==================== 回合执行与结算 ====================

    async def _execute_turn(self, event, user_id, umo, battle, battle_action, state_data):
        """执行单个战斗回合并更新状态"""
        turn_result = await self.battle_system.process_turn(battle, battle_action)
        turn_messages = "\n".join(turn_result.messages)

        if turn_result.battle_ended:
            async for resp in self._handle_battle_end_with_state(
                event, user_id, umo, battle, turn_result, turn_messages, state_data
            ):
                yield resp
            return

        # 战斗继续 - 保存精灵状态（塔内使用副本，不存档）
        if battle.battle_type.value != "tower":
            for m_data in battle.player_team:
                await self.pm.update_monster_from_dict(m_data.get("instance_id", ""), m_data)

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

    async def _handle_battle_end_with_state(
        self, event, user_id, umo, battle, turn_result, turn_messages, state_data
    ):
        """处理战斗结束（带状态管理）"""
        _, _, _, _, BattleType = self._get_imports()

        self.clear_active_battle(umo, user_id)
        from_explore = state_data.get("from_explore", False)

        if battle.battle_type == BattleType.TOWER:
            await self.plugin.db.async_clear_game_state(user_id)
            text = await self.plugin.tower_handlers.finish(
                user_id, battle, turn_result.winner, state_data.get("tower_floor", 0)
            )
            await self._recall_battle_message(event, user_id)
            yield event.plain_result(f"{turn_messages}\n\n{text}")
            return

        # 同步队伍血量与状态
        for m_data in battle.player_team:
            await self.pm.update_monster_from_dict(m_data.get("instance_id", ""), m_data)

        # 捕捉成功
        if turn_result.winner == "catch":
            caught_monster = turn_result.caught_monster
            if caught_monster:
                added = await self.pm.add_monster_from_dict(user_id, caught_monster)
                monster_name = caught_monster.get("nickname") or caught_monster.get("name", "???")
                rarity = caught_monster.get("rarity", 1)
                rarity_stars = "⭐" * rarity

                await self._recall_battle_message(event, user_id)
                if added:
                    yield event.plain_result(
                        f"{turn_messages}\n\n"
                        f"🎉 捕捉成功！\n"
                        f"━━━━━━━━━━━━━━━━━━━━\n"
                        f"✨ {monster_name} {rarity_stars} 成为了你的伙伴！\n"
                        f"💡 发送「精灵背包」查看你的精灵"
                    )
                else:
                    yield event.plain_result(
                        f"{turn_messages}\n\n"
                        f"⚠️ 精灵背包已满（上限 {self.pm.MAX_MONSTER_CAPACITY} 只），{monster_name} 遗憾地离开了…"
                    )
            exp_map = self.world_manager.get_active_map(user_id)
            if exp_map:
                self.world_manager.mark_monster_defeated(user_id)

        elif turn_result.winner == "player":
            exp_buff = await self.pm.get_buff_multiplier(user_id, "exp_rate")
            coin_buff = await self.pm.get_buff_multiplier(user_id, "coin_rate")
            exp_gained = int(battle.exp_gained * self.plugin.exp_multiplier * exp_buff)
            coins_gained = int(battle.coins_gained * self.plugin.coin_multiplier * coin_buff)

            # 训练师经验：按对手等级获得
            trainer_exp = int(
                sum(e.get("level", 1) for e in battle.enemy_team)
                * TRAINER_EXP_PER_LEVEL * self.plugin.exp_multiplier * exp_buff
            )
            trainer = await self.pm.add_exp(user_id, trainer_exp)

            # BOSS：首次击败发放首通奖励，掉落每天每个首领结算一次
            extra_lines = []
            if trainer.get("leveled_up"):
                extra_lines.append(f"🎓 训练师升到了 Lv.{trainer['new_level']}！")
            if battle.battle_type == BattleType.BOSS:
                record = await self.pm.record_boss_clear(user_id, battle.boss_id)
                if record.get("is_first_clear"):
                    first = battle.boss_config.get("rewards") or {}
                    exp_gained += int(first.get("exp") or 0)
                    coins_gained += int(first.get("coins") or 0)
                    diamonds = int(first.get("diamonds") or 0)
                    await self.pm.add_currency(user_id, diamonds=diamonds)
                    extra_lines.append(f"🎖️ 首次击败，已计入首通奖励（💎{diamonds} 钻石）")
                drops = battle.items_dropped
                if await self.pm.use_daily_quota(user_id, f"boss:{battle.boss_id}", 1) < 0:
                    drops = []
                    extra_lines.append("📦 今天已领取过该首领的掉落，明天再来吧")
                elif self.config.get_item("items", ELITE_GIFT) and \
                        await self.pm.use_daily_quota(user_id, "elite_gift", 1) >= 0:
                    drops = [*drops, {"item_id": ELITE_GIFT, "amount": 1}]
                for drop in drops:
                    drop_item = self.config.get_item("items", drop["item_id"])
                    if not drop_item:
                        continue
                    await self.pm.add_item(user_id, drop["item_id"], drop["amount"])
                    extra_lines.append(f"📦 掉落 {drop_item['name']} x{drop['amount']}")

            await self.pm.add_currency(user_id, coins=coins_gained)
            await self.pm.record_battle(user_id, is_win=True)

            level_up_messages = await self.grant_monster_exp(
                [m for m in await self.pm.get_team(user_id) if m.get("current_hp", 0) > 0], exp_gained
            )

            exp_map = self.world_manager.get_active_map(user_id)
            if exp_map:
                if battle.battle_type == BattleType.BOSS:
                    self.world_manager.mark_boss_defeated(user_id)
                else:
                    self.world_manager.mark_monster_defeated(user_id)

            level_up_text = "\n".join(extra_lines + level_up_messages)
            if level_up_text:
                level_up_text = "\n" + level_up_text

            await self._recall_battle_message(event, user_id)

            yield event.plain_result(
                f"{turn_messages}\n\n"
                f"🏆 战斗胜利！\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"获得 ✨{exp_gained} 精灵经验、🎓{trainer_exp} 训练师经验\n"
                f"获得 💰{coins_gained} 金币"
                f"{level_up_text}"
            )

        elif turn_result.winner == "enemy":
            await self.pm.record_battle(user_id, is_win=False)
            await self._recall_battle_message(event, user_id)
            yield event.plain_result(
                f"{turn_messages}\n\n"
                f"💀 战斗失败...\n"
                f"发送「精灵治疗」恢复精灵"
            )

        async for resp in self._restore_after_battle(event, user_id, state_data, from_explore):
            yield resp

    async def grant_monster_exp(self, team: list, total_exp: int) -> list:
        """把经验平分给队伍中的精灵并存档，返回升级提示"""
        MonsterInstance, _, _, _, _ = self._get_imports()
        messages = []
        for m_data in team:
            monster = MonsterInstance.from_dict(m_data, self.config)
            result = monster.add_exp(total_exp // len(team), self.config)
            if result["leveled_up"]:
                messages.append(f"🎉 {monster.get_display_name()} 升到了 Lv.{monster.level}！")
                messages.extend(monster.describe_new_skills(result, self.config))
                if result["can_evolve"]:
                    messages.append(f"✨ {monster.get_display_name()} 可以进化了！发送「精灵进化」查看")
            await self.pm.update_monster(monster)
        return messages

    async def _restore_after_battle(self, event, user_id, state_data, from_explore):
        """战斗结束或退出后，恢复探索状态或清除状态"""
        prefix = self.plugin.get_command_prefix(event)
        if from_explore:
            exp_map = self.world_manager.get_active_map(user_id)
            if exp_map:
                await self.plugin.db.async_set_game_state(
                    user_id,
                    "exploring",
                    {
                        "region_id": state_data.get("region_id", ""),
                        "region_name": state_data.get("region_name", ""),
                    },
                )

                region_name = state_data.get("region_name", "")
                if self.explore_handlers:
                    async for result in self.explore_handlers._send_map_image(
                        event,
                        exp_map,
                        region_name=region_name,
                        extra_text="\n📍 继续探索中...",
                    ):
                        yield result
                else:
                    map_text = self.world_manager.render_map(exp_map)
                    yield event.plain_result(
                        f"\n📍 继续探索中...\n\n"
                        f"{map_text}\n\n"
                        f"━━━━━━━━━━━━━━━━━━━━\n"
                        f"💡 发送「{prefix}坐标」继续移动"
                    )
            else:
                await self.plugin.db.async_clear_game_state(user_id)
        else:
            await self.plugin.db.async_clear_game_state(user_id)
