"""
战斗系统主模块

BattleSystem 是战斗系统的核心协调者，负责：
- 创建战斗（野外、BOSS）
- 处理回合流程
- 协调各个子模块的工作

设计思想：
- 采用组合模式，将各个职责委托给专门的处理器
- BattleSystem 本身只负责协调和流程控制
- 各个子模块保持独立，易于测试和维护
"""

import random
import uuid
from typing import Dict, List, Optional, TYPE_CHECKING

from .models import (
    BattleType,
    ActionType,
    BattleAction,
    TurnResult,
    BattleState,
)
from .constants import (
    SLEEP_WAKE_CHANCE,
    FREEZE_THAW_CHANCE,
    PARALYZE_SKIP_CHANCE,
    PARALYZE_SPEED_REDUCTION,
    BASE_COIN_REWARD,
    COIN_PER_LEVEL,
    BOSS_COIN_MULTIPLIER,
    DEFAULT_BASE_EXP,
)
from .damage_calculator import DamageCalculator
from .effect_processor import EffectProcessor, targets_self
from .held_items import HELD_KEY, held_percent, prepare_held_items
from .item_effects import BATTLE_BUFF_STATS, apply_medicine, clear_field_effects
from .status_handler import StatusHandler
from .weather_system import WeatherSystem
from .ai_controller import AIController
from .battle_renderer import BattleRenderer

if TYPE_CHECKING:
    from ..config_manager import ConfigManager


class BattleSystem:
    """
    战斗系统
    
    处理回合制战斗的所有逻辑，作为协调者组织各个子模块。
    
    子模块：
    - DamageCalculator: 伤害计算
    - EffectProcessor: 技能效果处理
    - StatusHandler: 状态效果处理
    - WeatherSystem: 天气系统
    - AIController: AI控制
    - BattleRenderer: 渲染器
    """

    def __init__(self, config_manager: "ConfigManager", player_manager=None):
        """
        初始化战斗系统
        
        Args:
            config_manager: 配置管理器
            player_manager: 玩家管理器（用于获取玩家buff、消耗道具等）
        """
        self.config = config_manager
        self.player_manager = player_manager
        self.catch_rate_multiplier: float = 1.0
        self.show_damage_details: bool = False
        self.auto_win: bool = False
        
        # 初始化子模块
        self.damage_calculator = DamageCalculator(config_manager)
        self.effect_processor = EffectProcessor(config_manager)
        self.status_handler = StatusHandler()
        self.weather_system = WeatherSystem(config_manager)
        self.ai_controller = AIController(config_manager)
        self.renderer = BattleRenderer(config_manager)

    def apply_settings(
        self,
        *,
        catch_rate_multiplier: float = 1.0,
        show_damage_details: bool = False,
        auto_win: bool = False,
    ) -> None:
        self.catch_rate_multiplier = max(0.1, float(catch_rate_multiplier or 1.0))
        self.show_damage_details = bool(show_damage_details)
        self.auto_win = bool(auto_win)

    # ==================== 战斗创建 ====================

    def create_wild_battle(
        self,
        player_id: str,
        player_team: List[Dict],
        wild_monster: Dict,
        weather: str = "clear"
    ) -> BattleState:
        """
        创建野外战斗
        
        Args:
            player_id: 玩家ID
            player_team: 玩家队伍
            wild_monster: 野生精灵数据
            weather: 天气
            
        Returns:
            战斗状态
        """
        prepare_held_items(player_team, self.config)
        return BattleState(
            battle_id=str(uuid.uuid4())[:8],
            battle_type=BattleType.WILD,
            player_id=player_id,
            player_team=player_team,
            player_active_index=0,
            enemy_team=[wild_monster],
            enemy_active_index=0,
            enemy_is_wild=True,
            weather=weather,
            can_catch=True,
        )

    def create_boss_battle(
        self,
        player_id: str,
        player_team: List[Dict],
        boss_id: str,
        weather: str = "clear"
    ) -> Optional[BattleState]:
        """
        创建BOSS战斗
        
        Args:
            player_id: 玩家ID
            player_team: 玩家队伍
            boss_id: BOSS ID
            weather: 天气
            
        Returns:
            战斗状态，如果BOSS不存在则返回None
        """
        from ..monster import MonsterInstance

        boss_config = self.config.get_item("bosses", boss_id)
        if not boss_config:
            return None

        # 获取精灵模板
        template_id = boss_config.get("monster_template_id")
        
        if template_id:
            monster_template = self.config.get_item("monsters", template_id)
            if not monster_template:
                return None
        else:
            if not boss_config.get("base_stats"):
                return None
            monster_template = {
                "id": boss_id,
                "name": boss_config.get("name", boss_id),
                "types": boss_config.get("types", ["normal"]),
                "base_stats": boss_config.get("base_stats"),
                "skills": boss_config.get("skills", []),
                "evolution": None,
                "description": boss_config.get("description", "")
            }

        # 创建BOSS精灵实例
        boss_level = boss_config.get("level", 30)
        boss_nature = boss_config.get("fixed_nature", "hardy")

        boss_monster = MonsterInstance.from_template(
            template=monster_template,
            level=boss_level,
            config_manager=self.config,
            nature_id=boss_nature,
        )

        # 应用BOSS属性倍率
        stat_multipliers = boss_config.get("stat_multipliers", {})
        boss_data = boss_monster.to_dict()

        for stat, multiplier in stat_multipliers.items():
            if stat in boss_data["stats"]:
                boss_data["stats"][stat] = int(boss_data["stats"][stat] * multiplier)

        # HP特殊处理
        hp_mult = stat_multipliers.get("hp", 1.0)
        boss_data["max_hp"] = int(boss_data["max_hp"] * hp_mult)
        boss_data["current_hp"] = boss_data["max_hp"]

        # 覆盖技能
        override_skills = boss_config.get("override_skills")
        if override_skills:
            boss_data["skills"] = override_skills[:4]

        # BOSS名称
        boss_data["name"] = boss_config.get("name", boss_data["name"])

        prepare_held_items(player_team, self.config)

        # 强制天气
        forced_weather = weather
        special_ability = boss_config.get("special_ability", "")
        if "eternal_winter" in special_ability:
            forced_weather = "hail"
        elif "eternal_sun" in special_ability:
            forced_weather = "sunny"

        return BattleState(
            battle_id=str(uuid.uuid4())[:8],
            battle_type=BattleType.BOSS,
            player_id=player_id,
            player_team=player_team,
            player_active_index=0,
            enemy_team=[boss_data],
            enemy_active_index=0,
            enemy_is_wild=False,
            boss_id=boss_id,
            boss_config=boss_config,
            weather=forced_weather,
            weather_turns=0,  # BOSS天气永久
            can_catch=False,
        )

    def create_tower_battle(
        self, player_id: str, player_team: List[Dict], enemies: List[Dict], weather: str, title: str
    ) -> BattleState:
        """创建无尽塔战斗，player_team 应为满血副本"""
        prepare_held_items(player_team, self.config)
        return BattleState(
            battle_id=str(uuid.uuid4())[:8],
            battle_type=BattleType.TOWER,
            player_id=player_id,
            player_team=player_team,
            enemy_team=enemies,
            enemy_is_wild=False,
            enemy_trainer_name=title,
            weather=weather,
            can_catch=False,
        )

    def create_pvp_battle(self, player_id: str, player_team: List[Dict], enemy_team: List[Dict]) -> BattleState:
        """创建玩家对战，双方队伍均应为满血副本"""
        prepare_held_items(player_team, self.config)
        prepare_held_items(enemy_team, self.config)
        return BattleState(
            battle_id=str(uuid.uuid4())[:8],
            battle_type=BattleType.PVP,
            player_id=player_id,
            player_team=player_team,
            enemy_team=enemy_team,
            enemy_is_wild=False,
            can_catch=False,
            turn_count=1,
        )

    # ==================== 玩家对战（轮流出手） ====================

    def next_pvp_actor(self, battle: BattleState) -> tuple:
        """返回 (轮到 player 方吗, 是否必须换上替补)；新回合开始时由速度决定先后"""
        for is_player in (True, False):
            if self._side_monster(battle, is_player).get("current_hp", 0) <= 0:
                return is_player, True
        if not battle.pvp_queue:
            first = self._is_player_faster(battle)
            battle.pvp_queue = [first, not first]
        return battle.pvp_queue[0], False

    def process_pvp_action(self, battle: BattleState, action: BattleAction, is_player: bool) -> TurnResult:
        """
        执行一方的行动。调用前须用 next_pvp_actor 确认轮到该方。
        双方都行动后结算天气、异常等回合末效果；守护持续到对手下一次行动为止。
        """
        result = TurnResult(turn_number=battle.turn_count, weather=battle.weather)
        actor = self._side_monster(battle, is_player)
        opponent = self._side_monster(battle, not is_player)

        # 替补上场不占用行动
        if actor.get("current_hp", 0) <= 0:
            result.messages.extend(self._execute_switch(battle, action, is_player)["messages"])
            return result

        battle.pvp_queue.pop(0)
        result.messages.extend(self._execute_action(battle, action, is_player)["messages"])
        opponent.pop("_protected", None)
        if not actor.get("_protected"):
            actor.pop("_protect_streak", None)
        if self._check_pvp_end(battle, result, is_player):
            return result

        # 倒下的一方失去本回合剩余的行动
        battle.pvp_queue = [
            side for side in battle.pvp_queue if self._side_monster(battle, side).get("current_hp", 0) > 0
        ]
        if not battle.pvp_queue:
            guards = [
                (m, {k: m[k] for k in ("_protected", "_protect_streak") if k in m})
                for m in (battle.player_monster, battle.enemy_monster)
            ]
            result.messages.extend(self._process_turn_end(battle))
            for monster, guard in guards:
                monster.update(guard)
            if not self._check_pvp_end(battle, result, None):
                battle.turn_count += 1
        return result

    def _check_pvp_end(self, battle: BattleState, result: TurnResult, actor_is_player: Optional[bool]) -> bool:
        """actor_is_player 为刚行动的一方：双方同时全倒时判其获胜，回合末同时全倒则为平局"""
        self._try_revive(battle.player_monster, result)
        self._try_revive(battle.enemy_monster, result)
        player_alive = bool(battle.get_player_available_monsters())
        enemy_alive = bool(battle.get_enemy_available_monsters())
        if player_alive and enemy_alive:
            return False
        if player_alive != enemy_alive:
            result.winner = "player" if player_alive else "enemy"
        else:
            result.winner = "draw" if actor_is_player is None else "player" if actor_is_player else "enemy"
        result.battle_ended = True
        battle.is_active = False
        return True

    @staticmethod
    def _side_monster(battle: BattleState, is_player: bool) -> Dict:
        return (battle.player_monster if is_player else battle.enemy_monster) or {}

    # ==================== 回合处理 ====================

    async def process_turn(
        self,
        battle: BattleState,
        player_action: BattleAction
    ) -> TurnResult:
        """
        处理一个完整回合
        
        Args:
            battle: 战斗状态
            player_action: 玩家行动
            
        Returns:
            回合结果
        """
        # 出战精灵已倒下：替补上场不消耗回合，敌方不行动
        active = battle.player_monster
        if active and active.get("current_hp", 0) <= 0 and player_action.action_type == ActionType.SWITCH:
            result = TurnResult(turn_number=battle.turn_count, weather=battle.weather)
            result.messages.extend(self._execute_switch(battle, player_action, True)["messages"])
            return result

        battle.turn_count += 1
        result = TurnResult(turn_number=battle.turn_count, weather=battle.weather)

        # 1. 检查捕捉
        if player_action.action_type == ActionType.CATCH:
            catch_result = await self._process_catch(battle, player_action)
            result.messages.append(catch_result["message"])
            if catch_result["success"]:
                result.battle_ended = True
                result.winner = "catch"
                result.caught_monster = catch_result.get("caught_monster", {})
                battle.is_active = False
                return result
            if not catch_result.get("ball_used"):
                battle.turn_count -= 1
                return result

            # 精灵球落空，对手趁机行动
            enemy_result = self._execute_action(battle, self.ai_controller.generate_enemy_action(battle), False)
            result.messages.extend(enemy_result.get("messages", []))
            result.actions.append(enemy_result)
            if not self._check_battle_end(battle, result):
                result.messages.extend(self._process_turn_end(battle))
                self._check_battle_end(battle, result)
            return result

        # 2. 生成敌方行动
        enemy_action = self.ai_controller.generate_enemy_action(battle)

        # 3. 决定行动顺序
        first_action, second_action, first_is_player = self._determine_action_order(
            battle, player_action, enemy_action
        )

        # 4. 执行第一个行动
        first_result = self._execute_action(battle, first_action, first_is_player)
        result.messages.extend(first_result.get("messages", []))
        result.actions.append(first_result)

        # 检查战斗是否结束
        if self._check_battle_end(battle, result):
            return result

        # 5. 执行第二个行动
        second_result = self._execute_action(battle, second_action, not first_is_player)
        result.messages.extend(second_result.get("messages", []))
        result.actions.append(second_result)

        # 检查战斗是否结束
        if self._check_battle_end(battle, result):
            return result

        # 6. 回合结束处理
        end_turn_messages = self._process_turn_end(battle)
        result.messages.extend(end_turn_messages)

        # 再次检查战斗是否结束
        self._check_battle_end(battle, result)

        return result

    def _determine_action_order(
        self,
        battle: BattleState,
        player_action: BattleAction,
        enemy_action: BattleAction
    ) -> tuple:
        """
        决定行动顺序
        
        Returns:
            (先手行动, 后手行动, 先手是否为玩家)
        """
        # 调试自动胜利模式下玩家始终先手
        if self.auto_win:
            return (player_action, enemy_action, True)

        # 换精灵和使用道具永远优先
        if player_action.action_type in (ActionType.SWITCH, ActionType.ITEM):
            return (player_action, enemy_action, True)
        if enemy_action.action_type == ActionType.SWITCH:
            return (enemy_action, player_action, False)

        # 获取技能优先度
        player_priority = 0
        enemy_priority = 0

        if player_action.action_type == ActionType.SKILL:
            skill = self.config.get_item("skills", player_action.skill_id)
            if skill:
                player_priority = skill.get("priority", 0)

        if enemy_action.action_type == ActionType.SKILL:
            skill = self.config.get_item("skills", enemy_action.skill_id)
            if skill:
                enemy_priority = skill.get("priority", 0)

        # 优先度不同，高优先度先手
        if player_priority != enemy_priority:
            if player_priority > enemy_priority:
                return (player_action, enemy_action, True)
            else:
                return (enemy_action, player_action, False)

        # 优先度相同，比较速度
        if self._is_player_faster(battle):
            return (player_action, enemy_action, True)
        return (enemy_action, player_action, False)

    def _is_player_faster(self, battle: BattleState) -> bool:
        """比较双方当前速度（含麻痹减速），相同则随机"""
        player_speed = self.damage_calculator.get_effective_stat(battle, True, "speed")
        enemy_speed = self.damage_calculator.get_effective_stat(battle, False, "speed")

        # 麻痹减速
        player_monster = battle.player_monster
        enemy_monster = battle.enemy_monster

        if player_monster and player_monster.get("status") == "paralyze":
            player_speed = int(player_speed * PARALYZE_SPEED_REDUCTION)
        if enemy_monster and enemy_monster.get("status") == "paralyze":
            enemy_speed = int(enemy_speed * PARALYZE_SPEED_REDUCTION)

        # 速度相同随机
        if player_speed == enemy_speed:
            return random.random() < 0.5
        return player_speed > enemy_speed

    def _execute_action(
        self,
        battle: BattleState,
        action: BattleAction,
        is_player: bool
    ) -> Dict:
        """执行一个行动"""
        result = {"success": True, "messages": []}

        if action.action_type == ActionType.SKILL:
            result = self._execute_skill(battle, action, is_player)
        elif action.action_type == ActionType.SWITCH:
            result = self._execute_switch(battle, action, is_player)
        elif action.action_type == ActionType.ITEM:
            result = self._execute_item(battle, action, is_player)

        return result

    def _execute_skill(
        self,
        battle: BattleState,
        action: BattleAction,
        is_player: bool
    ) -> Dict:
        """执行技能"""
        result = {"success": True, "messages": [], "damage": 0}
        auto_win = is_player and self.auto_win and battle.battle_type != BattleType.PVP

        attacker = battle.player_monster if is_player else battle.enemy_monster
        defender = battle.enemy_monster if is_player else battle.player_monster

        # 先手方已将其击倒时，不再行动
        if not attacker or not defender or attacker.get("current_hp", 0) <= 0:
            result["success"] = False
            return result

        attacker_name = attacker.get("nickname") or attacker.get("name", "???")
        defender_name = defender.get("nickname") or defender.get("name", "???")

        # 检查状态是否允许行动（调试自动胜利时玩家免控）
        status = attacker.get("status")
        if not auto_win:
            if status in ["sleep", "freeze"]:
                wake_chance = SLEEP_WAKE_CHANCE if status == "sleep" else FREEZE_THAW_CHANCE
                if random.random() < wake_chance:
                    attacker["status"] = None
                    status_name = "醒来了" if status == "sleep" else "解冻了"
                    result["messages"].append(f"{attacker_name} {status_name}！")
                else:
                    status_msg = "正在睡觉" if status == "sleep" else "被冻住了"
                    result["messages"].append(f"{attacker_name} {status_msg}，无法行动！")
                    return result

            if status == "paralyze":
                if random.random() < PARALYZE_SKIP_CHANCE:
                    result["messages"].append(f"{attacker_name} 麻痹了，无法行动！")
                    return result

        # 对手携带的装备使行动落空
        skip_chance = held_percent(defender, "skip_chance")
        if skip_chance and random.random() * 100 < skip_chance:
            result["messages"].append(f"{defender_name} 的{defender[HELD_KEY]['name']}扭曲了时空，{attacker_name} 行动失败！")
            return result

        # 获取技能数据
        skill = self.config.get_item("skills", action.skill_id)
        if not skill:
            result["success"] = False
            result["messages"].append("技能不存在！")
            return result

        skill_name = skill.get("name", action.skill_id)
        result["messages"].append(f"{attacker_name} 使用了 {skill_name}！")

        effects = skill.get("effects") or []
        hits_enemy = skill.get("power", 0) > 0 or any(not targets_self(e) for e in effects)

        if hits_enemy and defender.get("_protected") and not auto_win:
            result["messages"].append(f"{defender_name} 守护住了自己！")
            return result

        # 命中判定（调试自动胜利时必中；只对自己生效的技能不受命中影响）
        accuracy = skill.get("accuracy", 100)
        if hits_enemy and not auto_win and not self.damage_calculator.check_hit(battle, is_player, accuracy):
            result["messages"].append("但是没有命中！")
            result["is_missed"] = True
            return result

        # 计算伤害
        power = skill.get("power", 0)
        category = skill.get("category", "physical")

        if power > 0 and category in ["physical", "special"]:
            damage_result = self.damage_calculator.calculate_skill_damage(
                battle, attacker, defender, skill, is_player
            )

            damage = damage_result["damage"]
            if auto_win:
                damage = max(damage, defender.get("current_hp", 0) + defender.get("_shield", 0))
            result["damage"] = damage
            result["is_critical"] = damage_result["is_critical"]
            result["effectiveness"] = damage_result["effectiveness"]

            # 护盾吸收伤害
            shield = defender.get("_shield", 0)
            if shield > 0:
                absorbed_damage = min(shield, damage)
                defender["_shield"] = shield - absorbed_damage
                damage = damage - absorbed_damage
                if absorbed_damage > 0:
                    result["messages"].append(f"护盾吸收了 {absorbed_damage} 点伤害！")
                if defender["_shield"] <= 0:
                    defender["_shield"] = 0
                    defender["_shield_turns"] = 0
                    result["messages"].append(f"{defender_name} 的护盾被击碎了！")

            # 应用伤害
            defender["current_hp"] = max(0, defender["current_hp"] - damage)

            # 伤害消息
            if damage_result["is_critical"]:
                result["messages"].append("击中要害！")

            if damage_result["effectiveness"] > 1:
                result["messages"].append("效果拔群！")
            elif damage_result["effectiveness"] < 1:
                result["messages"].append("效果不佳...")

            result["messages"].append(f"造成了 {damage} 点伤害！")
            if self.show_damage_details:
                result["messages"].append(
                    f"[调试] 克制×{damage_result['effectiveness']:.2f}"
                    f" | 暴击:{'是' if damage_result['is_critical'] else '否'}"
                )

            # 携带装备的追加伤害
            proc_chance = held_percent(attacker, "proc_chance")
            if damage > 0 and defender["current_hp"] > 0 and proc_chance and random.random() * 100 < proc_chance:
                extra = min(defender["current_hp"], max(1, int(damage * held_percent(attacker, "proc_damage") / 100)))
                defender["current_hp"] -= extra
                result["messages"].append(f"{attacker[HELD_KEY]['name']}引发雷击，追加 {extra} 点伤害！")

            # 吸血效果处理
            drain_percent = attacker.get("_drain_percent", 0)
            if drain_percent > 0 and damage > 0:
                drain_amount = int(damage * drain_percent / 100)
                if drain_amount > 0:
                    old_hp = attacker["current_hp"]
                    attacker["current_hp"] = min(attacker["max_hp"], old_hp + drain_amount)
                    actual_drain = attacker["current_hp"] - old_hp
                    if actual_drain > 0:
                        result["messages"].append(f"{attacker_name} 吸取了 {actual_drain} HP！")

            # 检查击倒
            if defender["current_hp"] <= 0:
                result["messages"].append(f"{defender_name} 倒下了！")
                result["target_fainted"] = True

        # 处理技能效果
        effect_messages = self.effect_processor.process_skill_effects(
            battle, attacker, defender, effects, is_player, damage=result["damage"]
        )
        result["messages"].extend(effect_messages)

        # 调试自动胜利下若使用的是变化类技能也直接击败敌方
        if auto_win and defender.get("current_hp", 0) > 0:
            defender["current_hp"] = 0
            result["messages"].append(f"{defender_name} 倒下了！")
            result["target_fainted"] = True

        return result

    def _execute_switch(
        self,
        battle: BattleState,
        action: BattleAction,
        is_player: bool
    ) -> Dict:
        """执行换精灵"""
        result = {"success": True, "messages": []}

        team = battle.player_team if is_player else battle.enemy_team

        # 找到要换上的精灵
        switch_index = -1
        for i, m in enumerate(team):
            if m.get("instance_id") == action.switch_to_id:
                switch_index = i
                break

        if switch_index < 0:
            result["success"] = False
            result["messages"].append("找不到要换上的精灵！")
            return result

        new_monster = team[switch_index]
        if new_monster.get("current_hp", 0) <= 0:
            result["success"] = False
            result["messages"].append("无法换上已倒下的精灵！")
            return result

        # 执行交换
        old_monster = battle.player_monster if is_player else battle.enemy_monster
        old_name = old_monster.get("nickname") or old_monster.get("name", "???") if old_monster else "???"
        new_name = new_monster.get("nickname") or new_monster.get("name", "???")

        if old_monster:
            clear_field_effects(old_monster)
        if is_player:
            battle.player_active_index = switch_index
            battle.reset_player_stat_stages()
        else:
            battle.enemy_active_index = switch_index
            battle.reset_enemy_stat_stages()

        if old_monster and old_monster.get("current_hp", 0) > 0:
            result["messages"].append(f"{old_name} 退下了！")
        result["messages"].append(f"去吧，{new_name}！")

        return result

    def _execute_item(
        self,
        battle: BattleState,
        action: BattleAction,
        is_player: bool
    ) -> Dict:
        """执行使用道具"""
        result = {"success": True, "messages": []}

        item = self.config.get_item("items", action.item_id)
        if not item:
            result["success"] = False
            result["messages"].append("道具不存在！")
            return result

        item_name = item.get("name", action.item_id)
        target_monster = battle.player_monster if is_player else battle.enemy_monster

        if not target_monster:
            result["success"] = False
            return result

        target_name = target_monster.get("nickname") or target_monster.get("name", "???")

        result["messages"].append(f"使用了 {item_name}！")

        effect = item.get("effect") or {}

        # 战斗强化剂：本场战斗内持续有效，重复使用不叠加
        if effect.get("battle_buff"):
            percent = effect.get("buff_percent", 0)
            for stat in BATTLE_BUFF_STATS.get(effect["battle_buff"], []):
                key = f"_item_buff_{stat}"
                target_monster[key] = max(target_monster.get(key, 0), percent)
            result["messages"].append(f"{target_name} 的能力提升了 {percent}%！（本场战斗有效）")
            return result

        result["messages"].extend(apply_medicine(target_monster, item))
        return result

    def get_catch_hp_modifier(self, enemy_monster: Dict) -> float:
        """目标血量对捕捉率的修正：血量越低越容易捕捉"""
        hp_config = (self.config.catch_config or {}).get("hp_modifier", {})
        hp_min = hp_config.get("min_multiplier", 0.0)
        hp_max = hp_config.get("max_multiplier", 1.0)
        hp_percent = enemy_monster.get("current_hp", 0) / max(1, enemy_monster.get("max_hp", 1))
        return hp_max - (hp_max - hp_min) * max(0.01, min(1.0, hp_percent))

    def get_ball_rate(self, battle: BattleState, ball_id: str) -> float:
        """精灵球在当前战斗中的实际倍率（含速度球、重量球等特殊条件）"""
        ball = self.config.get_item("items", ball_id) or {}
        effect = ball.get("effect") or {}
        multipliers = (self.config.catch_config or {}).get("ball_multipliers", {})
        rate = multipliers.get(ball_id, effect.get("capture_rate", 1.0))
        enemy = battle.enemy_monster or {}

        if effect.get("condition") == "early_battle" and battle.turn_count > 3:
            rate = 1.0
        if effect.get("bonus_per_level"):
            rate = min(3.0, rate + effect["bonus_per_level"] * enemy.get("level", 1))
        if effect.get("legendary_bonus") and enemy.get("rarity", 3) >= 5:
            rate *= effect["legendary_bonus"]
        if effect.get("element_bonus") and effect["element_bonus"] not in enemy.get("types", []):
            rate = 1.0
        return rate

    def get_catch_chance(self, battle: BattleState, ball_id: str, buff_multiplier: float = 1.0) -> float:
        """计算最终捕捉率"""
        catch_config = self.config.catch_config or {}
        enemy = battle.enemy_monster or {}
        base_rate = catch_config.get("rarity_catch_rates", {}).get(str(enemy.get("rarity", 3)), 0.5)
        chance = (
            base_rate
            * self.get_catch_hp_modifier(enemy)
            * self.get_ball_rate(battle, ball_id)
            * self.catch_rate_multiplier
            * buff_multiplier
        )
        # 同时兼容顶层 min_catch_rate/max_catch_rate 与嵌套 catch_rate_cap
        cap = catch_config.get("catch_rate_cap", {})
        min_rate = catch_config.get("min_catch_rate", cap.get("min", 0.05))
        max_rate = catch_config.get("max_catch_rate", cap.get("max", 0.95))
        return max(min_rate, min(max_rate, chance))

    async def _process_catch(self, battle: BattleState, action: BattleAction) -> Dict:
        """处理捕捉行动"""
        if not battle.can_catch:
            return {"success": False, "message": "❌ 无法捕捉这只精灵！"}

        enemy_monster = battle.enemy_monster
        if not enemy_monster:
            return {"success": False, "message": "❌ 没有目标！"}

        ball_id = action.ball_id
        if not ball_id:
            return {"success": False, "message": "❌ 请选择要使用的精灵球！"}

        # 获取精灵球配置
        ball_config = self.config.get_item("items", ball_id)
        if not ball_config or ball_config.get("type") != "capture":
            return {"success": False, "message": f"❌ {ball_id} 不是有效的精灵球！"}

        # 消耗精灵球
        if self.player_manager and battle.player_id:
            has_ball = await self.player_manager.has_item(battle.player_id, ball_id, 1)
            if not has_ball:
                return {"success": False, "message": f"❌ 你没有 {ball_id}！"}
            await self.player_manager.use_item(battle.player_id, ball_id, 1)

        # 玩家增益
        buff_multiplier = 1.0
        buff_msg = ""
        if self.player_manager and battle.player_id:
            buff_multiplier = await self.player_manager.get_catch_multiplier(battle.player_id)
            if buff_multiplier > 1.0:
                buff_msg = f" (🍀+{round((buff_multiplier-1)*100)}%)"

        monster_rarity = enemy_monster.get("rarity", 3)
        current_hp = enemy_monster.get("current_hp", 0)
        max_hp = enemy_monster.get("max_hp", 1)
        hp_percent = current_hp / max(1, max_hp)
        hp_modifier = self.get_catch_hp_modifier(enemy_monster)
        catch_chance = self.get_catch_chance(battle, ball_id, buff_multiplier)

        enemy_name = enemy_monster.get("nickname") or enemy_monster.get("name", "???")
        rarity_stars = "⭐" * monster_rarity
        
        # 构建捕捉信息
        ball_name = ball_config.get("name", ball_id)
        hp_display = f"{current_hp}/{max_hp} ({hp_percent*100:.0f}%)"
        catch_info = f"🎯 使用了 {ball_name}！\n"
        catch_info += f"❤️ 目标血量: {hp_display} (修正×{hp_modifier:.2f})\n"
        catch_info += f"📊 捕捉率: {catch_chance*100:.1f}%{buff_msg}\n"

        if random.random() < catch_chance:
            if (ball_config.get("effect") or {}).get("heal_after_capture"):
                enemy_monster["current_hp"] = max_hp
                enemy_monster["status"] = None
            return {
                "success": True,
                "message": f"{catch_info}✨ 捕捉成功！{enemy_name} {rarity_stars} 成为了你的伙伴！",
                "caught_monster": enemy_monster,
                "ball_used": ball_id,
                "catch_rate": catch_chance
            }
        else:
            return {
                "success": False, 
                "message": f"{catch_info}💨 捕捉失败！{enemy_name} 挣脱了！",
                "ball_used": ball_id,
                "catch_rate": catch_chance
            }

    def _process_turn_end(self, battle: BattleState) -> List[str]:
        """处理回合结束效果"""
        messages = []

        # 天气伤害
        weather_messages = self.weather_system.apply_weather_damage(battle)
        messages.extend(weather_messages)

        # 状态伤害（烧伤、中毒）
        status_messages = self.status_handler.apply_status_damage(battle)
        messages.extend(status_messages)

        # 寄生种子、噩梦、束缚
        messages.extend(self.status_handler.apply_lingering_damage(battle))

        # 回复效果
        regen_messages = self.status_handler.apply_regen_effects(battle)
        messages.extend(regen_messages)

        # 天气回合减少
        weather_decay_messages = self.weather_system.process_weather_turn(battle)
        messages.extend(weather_decay_messages)

        return messages

    def _try_revive(self, monster: Optional[Dict], result: TurnResult) -> None:
        """携带装备的复活效果，每场战斗每只精灵只判定一次"""
        chance = held_percent(monster, "revive_chance")
        if not chance or monster.get("current_hp", 0) > 0 or monster[HELD_KEY].get("revive_used"):
            return
        monster[HELD_KEY]["revive_used"] = True
        if random.random() * 100 < chance:
            monster["current_hp"] = max(1, int(monster["max_hp"] * held_percent(monster, "revive_hp") / 100))
            monster["status"] = None
            name = monster.get("nickname") or monster.get("name", "???")
            result.messages.append(f"{name} 在{monster[HELD_KEY]['name']}的力量中重新站了起来！")

    def _check_battle_end(self, battle: BattleState, result: TurnResult) -> bool:
        """检查战斗是否结束"""
        self._try_revive(battle.player_monster, result)

        # 检查玩家队伍
        player_available = battle.get_player_available_monsters()
        if not player_available:
            result.battle_ended = True
            result.winner = "enemy"
            battle.is_active = False
            result.messages.append("你的精灵全部倒下了...")
            return True

        # 检查敌方队伍
        enemy_available = battle.get_enemy_available_monsters()
        if not enemy_available:
            result.battle_ended = True
            result.winner = "player"
            battle.is_active = False

            # 计算奖励
            self._calculate_battle_rewards(battle, battle.luck)
            result.messages.append("战斗胜利！")
            return True

        # 当前精灵倒下，需要换人
        if battle.player_monster and battle.player_monster.get("current_hp", 0) <= 0:
            result.player_monster_fainted = True

        if battle.enemy_monster and battle.enemy_monster.get("current_hp", 0) <= 0:
            result.enemy_monster_fainted = True
            # 敌方自动换下一只
            for i, m in enumerate(battle.enemy_team):
                if m.get("current_hp", 0) > 0:
                    battle.enemy_active_index = i
                    enemy_name = m.get("nickname") or m.get("name", "???")
                    result.messages.append(f"对手派出了 {enemy_name}！")
                    break

        return False

    def _calculate_battle_rewards(self, battle: BattleState, luck: float = 1.0):
        """计算战斗奖励"""
        from ..formulas import GameFormulas
        
        # 经验计算
        total_exp = 0
        for enemy in battle.enemy_team:
            template = self.config.get_item("monsters", enemy.get("template_id", ""))
            base_exp = template.get("base_exp", DEFAULT_BASE_EXP) if template else DEFAULT_BASE_EXP

            exp = GameFormulas.calculate_exp_gain(
                base_exp=base_exp,
                enemy_level=enemy.get("level", 1),
                player_level=battle.player_monster.get("level", 1) if battle.player_monster else 1,
                is_wild=battle.enemy_is_wild,
                is_boss=(battle.battle_type == BattleType.BOSS)
            )
            total_exp += exp

        battle.exp_gained = total_exp

        # 金币计算
        base_coins = BASE_COIN_REWARD
        for enemy in battle.enemy_team:
            base_coins += enemy.get("level", 1) * COIN_PER_LEVEL

        if battle.battle_type == BattleType.BOSS:
            base_coins *= BOSS_COIN_MULTIPLIER

        battle.coins_gained = base_coins

        # BOSS掉落
        if battle.battle_type == BattleType.BOSS and battle.boss_config:
            rewards = battle.boss_config.get("rewards", {})
            drops = rewards.get("drops", [])

            for drop in drops:
                if random.random() < drop.get("chance", 0) * luck:
                    battle.items_dropped.append({
                        "item_id": drop.get("item_id"),
                        "amount": drop.get("amount", 1)
                    })

    # ==================== 渲染方法 ====================

    def get_battle_status_text(self, battle: BattleState) -> str:
        """获取战斗状态文本"""
        return self.renderer.get_battle_status_text(battle)

    def get_skill_menu_text(self, battle: BattleState) -> str:
        """获取技能选择菜单"""
        return self.renderer.get_skill_menu_text(battle)
