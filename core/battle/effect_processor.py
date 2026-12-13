"""
技能效果处理器

负责处理技能的附加效果，包括：
- 状态效果（烧伤、麻痹、中毒等）
- 能力变化（攻击提升、防御降低等）
- 治疗效果
- 护盾效果
- Buff/Debuff效果
"""

import random
from typing import Dict, List, TYPE_CHECKING

from .constants import (
    STAT_STAGE_MIN,
    STAT_STAGE_MAX,
    STAT_NAMES_CN,
    STATUS_NAMES_CN,
    STATUS_IMMUNITY,
    DEFAULT_REGEN_DURATION,
    DEFAULT_SHIELD_DURATION,
    DEFAULT_CONFUSE_DURATION,
    DEFAULT_BUFF_DURATION,
    DEFAULT_NIGHTMARE_DURATION,
    DEFAULT_TRAP_DURATION,
    MAX_BUFF_PERCENT,
    MAX_DEBUFF_PERCENT,
    STATUS_ALIASES,
)

if TYPE_CHECKING:
    from .models import BattleState


# 始终作用于使用者自身的效果
SELF_EFFECTS = {"heal", "regen", "shield", "drain", "protect", "recoil", "critical", "crit_up"}


def targets_self(effect: Dict) -> bool:
    """效果是否作用于使用者自身：未写 target 时，增益默认给自己，减益和状态默认给对手。"""
    effect_type = effect.get("type", "")
    if effect_type in SELF_EFFECTS:
        return True
    target = effect.get("target")
    if target:
        return target == "self"
    return effect_type.endswith("_up")


class EffectProcessor:
    """
    技能效果处理器
    
    处理技能的所有附加效果。
    """

    def __init__(self, config_manager=None):
        self.config = config_manager

    def process_skill_effects(
        self,
        battle: "BattleState",
        attacker: Dict,
        defender: Dict,
        effects: List[Dict],
        is_player: bool,
        damage: int = 0
    ) -> List[str]:
        """
        处理技能附加效果
        
        Args:
            battle: 战斗状态
            attacker: 攻击方精灵
            defender: 防御方精灵
            effects: 效果列表
            is_player: 攻击方是否为玩家
            damage: 本次技能造成的伤害（用于反伤）
            
        Returns:
            效果消息列表
        """
        messages = []
        attacker_name = attacker.get("nickname") or attacker.get("name", "???")
        defender_name = defender.get("nickname") or defender.get("name", "???")

        for effect in effects:
            effect_type = effect.get("type", "")
            effect_type = STATUS_ALIASES.get(effect_type, effect_type)
            on_self = targets_self(effect)

            # 对手已倒下时，不再结算针对对手的效果
            if not on_self and defender.get("current_hp", 0) <= 0:
                continue

            chance = effect.get("chance", 100)
            value = effect.get("value", 0)

            # 概率判定
            if random.random() * 100 > chance:
                continue

            # 反伤按实际造成的伤害计算
            if effect_type == "recoil":
                if damage > 0:
                    recoil = max(1, int(damage * value / 100))
                    attacker["current_hp"] = max(0, attacker["current_hp"] - recoil)
                    messages.append(f"{attacker_name} 受到反作用力！(-{recoil})")
                    if attacker["current_hp"] <= 0:
                        messages.append(f"{attacker_name} 倒下了！")
                continue

            # 吸血按本次造成的伤害回复
            if effect_type == "drain":
                healed = min(int(damage * value / 100), attacker["max_hp"] - attacker["current_hp"])
                if healed > 0:
                    attacker["current_hp"] += healed
                    messages.append(f"{attacker_name} 吸取了 {healed} HP！")
                continue

            # 根据效果类型分发处理
            effect_messages = self._process_single_effect(
                battle, attacker, defender, effect_type, value, effect,
                is_player, attacker_name, defender_name
            )
            messages.extend(effect_messages)

        return messages
    
    def _process_single_effect(
        self,
        battle: "BattleState",
        attacker: Dict,
        defender: Dict,
        effect_type: str,
        value: int,
        effect: Dict,
        is_player: bool,
        attacker_name: str,
        defender_name: str
    ) -> List[str]:
        """处理单个效果"""
        messages = []
        
        # 状态效果
        if effect_type in STATUS_NAMES_CN:
            weather = (self.config.get_item("weathers", battle.weather) if self.config else None) or {}
            if effect_type in (weather.get("prevent_status") or []):
                msg = f"{weather.get('name', '天气')}使 {defender_name} 不会陷入{STATUS_NAMES_CN[effect_type]}！"
            else:
                msg = self._apply_status_effect(defender, effect_type, defender_name)
            if msg:
                messages.append(msg)
                
        # 百分比增益/减益（带持续回合，或数值超出能力等级范围）
        elif effect_type.endswith(("_up", "_down")) and effect_type != "crit_up" and (
            "duration" in effect or abs(value) > STAT_STAGE_MAX
        ):
            on_self = targets_self(effect)
            apply = self._apply_percent_buff if effect_type.endswith("_up") else self._apply_percent_debuff
            messages.append(apply(
                attacker if on_self else defender, effect_type, abs(value), effect,
                attacker_name if on_self else defender_name
            ))

        # 能力等级变化
        elif effect_type.endswith(("_up", "_down")) and effect_type != "crit_up":
            msg = self._apply_stat_stage_change(
                battle, attacker, defender, effect_type, value, effect,
                is_player, attacker_name, defender_name
            )
            if msg:
                messages.append(msg)
                
        # 治疗效果
        elif effect_type == "heal":
            msg = self._apply_heal(attacker, value, attacker_name)
            if msg:
                messages.append(msg)
                
        # 回复状态
        elif effect_type == "regen":
            msg = self._apply_regen(attacker, value, effect, attacker_name)
            if msg:
                messages.append(msg)
                
        # 护盾效果
        elif effect_type == "shield":
            msg = self._apply_shield(attacker, value, effect, attacker_name)
            if msg:
                messages.append(msg)
                
        # 守护：本回合免疫对手的技能，连续使用成功率减半
        elif effect_type == "protect":
            streak = attacker.get("_protect_streak", 0)
            attacker["_protect_streak"] = streak + 1
            if random.random() < 0.5 ** streak:
                attacker["_protected"] = True
                messages.append(f"{attacker_name} 进入了守护姿态！")
            else:
                attacker["_protect_streak"] = 0
                messages.append("但是守护失败了！")

        # 持续扣血效果（换下场后解除）
        elif effect_type == "leech_seed":
            if "grass" in defender.get("types", []):
                messages.append(f"对 {defender_name} 没有效果...")
            elif not defender.get("_leech_seed"):
                defender["_leech_seed"] = True
                messages.append(f"{defender_name} 被种下了寄生种子！")

        elif effect_type == "nightmare":
            if not defender.get("_nightmare_turns"):
                defender["_nightmare_turns"] = effect.get("turns", DEFAULT_NIGHTMARE_DURATION)
                messages.append(f"{defender_name} 陷入了噩梦！")

        elif effect_type == "trap":
            if not defender.get("_trap_turns"):
                defender["_trap_turns"] = effect.get("turns", DEFAULT_TRAP_DURATION)
                messages.append(f"{defender_name} 被困住了！")

        # 混乱效果
        elif effect_type == "confuse":
            msg = self._apply_confuse(defender, effect, defender_name)
            if msg:
                messages.append(msg)

        return messages
    
    def _apply_status_effect(
        self,
        defender: Dict,
        status: str,
        defender_name: str
    ) -> str:
        """应用状态效果"""
        if defender["current_hp"] <= 0 or defender.get("status"):
            return ""
            
        # 属性免疫检查
        defender_types = defender.get("types", [])
        immune_type = STATUS_IMMUNITY.get(status)
        
        if immune_type and immune_type in defender_types:
            return ""
            
        defender["status"] = status
        return f"{defender_name} 陷入了{STATUS_NAMES_CN[status]}状态！"
    
    def _apply_stat_stage_change(
        self,
        battle: "BattleState",
        attacker: Dict,
        defender: Dict,
        effect_type: str,
        value: int,
        effect: Dict,
        is_player: bool,
        attacker_name: str,
        defender_name: str
    ) -> str:
        """应用能力等级变化"""
        is_up = effect_type.endswith("_up")
        stat_name = effect_type.replace("_up", "").replace("_down", "")
        
        stages = (abs(value) or 1) * (1 if is_up else -1)
        target_is_self = targets_self(effect)
        
        if target_is_self:
            target_name = attacker_name
            stat_stages = battle.player_stat_stages if is_player else battle.enemy_stat_stages
        else:
            target_name = defender_name
            stat_stages = battle.enemy_stat_stages if is_player else battle.player_stat_stages
        
        if stat_name not in stat_stages:
            return ""
            
        old_stage = stat_stages[stat_name]
        new_stage = max(STAT_STAGE_MIN, min(STAT_STAGE_MAX, old_stage + stages))
        stat_stages[stat_name] = new_stage
        
        if new_stage != old_stage:
            change_text = "提高了" if is_up else "降低了"
            return f"{target_name} 的{STAT_NAMES_CN.get(stat_name, stat_name)}{change_text}！"
        
        return ""
    
    def _apply_heal(self, attacker: Dict, value: int, attacker_name: str) -> str:
        """应用治疗效果"""
        heal_amount = int(attacker.get("max_hp", 100) * value / 100)
        old_hp = attacker["current_hp"]
        attacker["current_hp"] = min(attacker["max_hp"], old_hp + heal_amount)
        actual_heal = attacker["current_hp"] - old_hp
        
        if actual_heal > 0:
            return f"{attacker_name} 恢复了 {actual_heal} HP！"
        return ""
    
    def _apply_regen(
        self,
        attacker: Dict,
        value: int,
        effect: Dict,
        attacker_name: str
    ) -> str:
        """应用回复状态"""
        duration = effect.get("duration", DEFAULT_REGEN_DURATION)
        attacker["_regen"] = value
        attacker["_regen_turns"] = duration
        return f"{attacker_name} 被治愈之力包围！（持续{duration}回合）"
    
    def _apply_shield(
        self,
        attacker: Dict,
        value: int,
        effect: Dict,
        attacker_name: str
    ) -> str:
        """应用护盾效果"""
        duration = effect.get("duration", DEFAULT_SHIELD_DURATION)
        shield_amount = int(attacker.get("max_hp", 100) * value / 100)
        attacker["_shield"] = attacker.get("_shield", 0) + shield_amount
        attacker["_shield_turns"] = duration
        return f"{attacker_name} 获得了 {shield_amount} 点护盾！（持续{duration}回合）"
    
    def _apply_percent_buff(
        self,
        attacker: Dict,
        effect_type: str,
        value: int,
        effect: Dict,
        attacker_name: str
    ) -> str:
        """应用百分比Buff"""
        stat_name = effect_type.replace("_up", "")
        duration = effect.get("duration", DEFAULT_BUFF_DURATION)
        
        buff_key = f"_buff_{stat_name}"
        buff_turns_key = f"_buff_{stat_name}_turns"
        
        attacker[buff_key] = min(MAX_BUFF_PERCENT, attacker.get(buff_key, 0) + value)
        # 施放当回合结束时也会递减，多记 1 回合才是完整的持续时间
        attacker[buff_turns_key] = max(attacker.get(buff_turns_key, 0), duration + 1)
        
        return f"{attacker_name} 的{STAT_NAMES_CN.get(stat_name, stat_name)}提升了{value}%！（持续{duration}回合）"
    
    def _apply_percent_debuff(
        self,
        defender: Dict,
        effect_type: str,
        value: int,
        effect: Dict,
        defender_name: str
    ) -> str:
        """应用百分比Debuff"""
        stat_name = effect_type.replace("_down", "")
        duration = effect.get("duration", DEFAULT_BUFF_DURATION)
        
        debuff_key = f"_debuff_{stat_name}"
        debuff_turns_key = f"_debuff_{stat_name}_turns"
        
        defender[debuff_key] = min(MAX_DEBUFF_PERCENT, defender.get(debuff_key, 0) + value)
        defender[debuff_turns_key] = max(defender.get(debuff_turns_key, 0), duration + 1)
        
        return f"{defender_name} 的{STAT_NAMES_CN.get(stat_name, stat_name)}降低了{value}%！（持续{duration}回合）"
    
    def _apply_confuse(
        self,
        defender: Dict,
        effect: Dict,
        defender_name: str
    ) -> str:
        """应用混乱效果"""
        if defender["current_hp"] <= 0 or defender.get("_confused"):
            return ""
            
        duration = effect.get("duration", DEFAULT_CONFUSE_DURATION)
        defender["_confused"] = True
        defender["_confused_turns"] = duration
        return f"{defender_name} 陷入了混乱！（持续{duration}回合）"
