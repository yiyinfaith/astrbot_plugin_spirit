"""
AI控制器

负责由程序决定的行动，包括：
- 普通野怪AI（随机选择）
- BOSS AI（智能选择克制技能）
- 玩家的自动战斗（选择预期伤害最高的技能与最合适的替补）
"""

import random
from typing import Dict, List, TYPE_CHECKING

from .constants import STRUGGLE_ID
from .held_items import held_percent
from .models import ActionType, BattleAction, BattleType

if TYPE_CHECKING:
    from .models import BattleState
    from ..config_manager import ConfigManager


class AIController:
    """
    AI控制器
    
    负责生成敌方的行动决策。
    """
    
    def __init__(self, config_manager: "ConfigManager"):
        """
        初始化AI控制器
        
        Args:
            config_manager: 配置管理器
        """
        self.config = config_manager
    
    def generate_enemy_action(self, battle: "BattleState") -> BattleAction:
        """
        生成敌方AI行动
        
        Args:
            battle: 战斗状态
            
        Returns:
            敌方行动
        """
        enemy_monster = battle.enemy_monster

        if not enemy_monster:
            return BattleAction(action_type=ActionType.SKILL, actor_id="")

        # 获取可用技能
        skills = enemy_monster.get("skills", [])
        if not skills:
            skills = [STRUGGLE_ID]

        # AI策略：BOSS更智能
        if battle.battle_type == BattleType.BOSS:
            skill_id = self._boss_ai_select_skill(battle, skills)
        else:
            # 普通AI：随机选择
            skill_id = random.choice(skills)

        return BattleAction(
            action_type=ActionType.SKILL,
            actor_id=enemy_monster.get("instance_id", ""),
            target_id=battle.player_monster.get("instance_id", "") if battle.player_monster else "",
            skill_id=skill_id
        )
    
    def _boss_ai_select_skill(self, battle: "BattleState", skills: List[str]) -> str:
        """
        BOSS AI技能选择
        
        优先选择对玩家精灵克制的技能。
        
        Args:
            battle: 战斗状态
            skills: 可用技能列表
            
        Returns:
            选择的技能ID
        """
        from ..formulas import GameFormulas
        
        player_monster = battle.player_monster
        if not player_monster:
            return random.choice(skills)

        player_types = player_monster.get("types", [])
        type_chart = self.config.types

        # 优先选择克制技能
        best_skill = None
        best_score = 0

        for skill_id in skills:
            skill = self.config.get_item("skills", skill_id)
            if not skill:
                continue

            skill_type = skill.get("type", "normal")
            effectiveness = GameFormulas.get_type_effectiveness(
                skill_type, player_types, type_chart
            )

            power = skill.get("power", 0)
            score = effectiveness * power

            if score > best_score:
                best_score = score
                best_skill = skill_id

        return best_skill if best_skill else random.choice(skills)

    # ==================== 玩家自动战斗 ====================

    def _expected_damage(self, battle: "BattleState", attacker: Dict, skill_id: str) -> float:
        """技能对当前对手的相对预期伤害，只用于比较高低"""
        from ..formulas import GameFormulas

        skill = self.config.get_item("skills", skill_id) or {}
        foe, kind = battle.enemy_monster, skill.get("type", "normal")
        attack, defense = (
            ("attack", "defense") if skill.get("category") == "physical" else ("sp_attack", "sp_defense")
        )
        weather = (self.config.get_item("weathers", battle.weather) or {}).get("effects", {})
        return (
            skill.get("power", 0)
            * attacker["stats"].get(attack, 1) / max(1, foe["stats"].get(defense, 1))
            * GameFormulas.get_type_effectiveness(kind, foe.get("types", []), self.config.types)
            * (1.5 if kind in attacker.get("types", []) else 1)
            * weather.get(kind, {}).get("power_mod", 1)
            * (1 + held_percent(attacker, "type_boost", kind) / 100)
            * min(100, skill.get("accuracy", 100)) / 100
        )

    def pick_player_skill(self, battle: "BattleState") -> str:
        """预期伤害最高的技能；没有攻击技能时随机"""
        me = battle.player_monster
        skills = me.get("skills") or [STRUGGLE_ID]
        damage = {s: self._expected_damage(battle, me, s) for s in skills}
        best = max(skills, key=damage.get)
        return best if damage[best] > 0 else random.choice(skills)

    def pick_replacement(self, battle: "BattleState") -> Dict:
        """倒下后换上谁：打得更疼、又不容易被对手属性克制的优先"""
        from ..formulas import GameFormulas

        def score(m: Dict) -> float:
            danger = max(
                (GameFormulas.get_type_effectiveness(t, m.get("types", []), self.config.types)
                 for t in battle.enemy_monster.get("types", [])),
                default=1,
            )
            hit = max((self._expected_damage(battle, m, s) for s in m.get("skills", [])), default=0)
            return (hit + 1) * m.get("level", 1) / max(0.25, danger)

        return max((m for _, m in battle.get_player_available_monsters()), key=score)
