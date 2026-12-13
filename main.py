"""精灵对战插件主入口（AstrBot v4.30+ 规范，全指令统一「精灵」前缀、内嵌 WebUI 管理面板）。"""

from __future__ import annotations

from pathlib import Path
from typing import Any, AsyncIterator

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, StarTools
from astrbot.core.star.filter.command import GreedyStr

from .core import BattleSystem, ConfigManager, PlayerManager, WorldManager
from .core.forward import maybe_forward
from .database import Database
from .handlers import (
    BattleHandlers,
    ExploreHandlers,
    MonsterHandlers,
    PlayerHandlers,
    PvpHandlers,
    TowerHandlers,
)
from .webui import SpiritAdminAPI

PLUGIN_NAME = "astrbot_plugin_spirit"
PLUGIN_VERSION = "1.0.0"


def _safe_int(value: Any, default: int, minimum: int | None = None, maximum: int | None = None) -> int:
    try:
        if isinstance(value, bool):
            raise ValueError
        num = int(value)
    except (TypeError, ValueError):
        num = default
    if minimum is not None and num < minimum:
        num = minimum
    if maximum is not None and num > maximum:
        num = maximum
    return num


def _safe_float(
    value: Any, default: float, minimum: float | None = None, maximum: float | None = None
) -> float:
    try:
        if isinstance(value, bool):
            raise ValueError
        num = float(value)
    except (TypeError, ValueError):
        num = default
    if minimum is not None and num < minimum:
        num = minimum
    if maximum is not None and num > maximum:
        num = maximum
    return num


class SpiritGamePlugin(Star):
    """精灵对战主插件"""

    def __init__(self, context: Context, config: AstrBotConfig | None = None):
        super().__init__(context)

        self.plugin_id = PLUGIN_NAME
        self.version = PLUGIN_VERSION
        self.astrbot_config = config if isinstance(config, dict) else {}

        # ==================== 路径配置 ====================
        self.plugin_dir = Path(__file__).resolve().parent
        self.default_data_path = self.plugin_dir / "data"
        self.plugin_data_path = Path(StarTools.get_data_dir(PLUGIN_NAME))
        self.plugin_data_path.mkdir(parents=True, exist_ok=True)

        # ==================== 初始化核心系统 ====================
        self.game_config = ConfigManager(
            data_path=self.plugin_data_path,
            default_data_path=self.default_data_path,
        )
        self.db = Database(self.plugin_data_path / "game.db")
        if "items" in self.game_config.upgraded_configs:
            self.db.rename_item("VIP体力药水", "大体力药水")
        self.player_manager = PlayerManager(self.db, self.game_config)
        self.battle_system = BattleSystem(self.game_config, self.player_manager)
        self.world_manager = WorldManager(self.game_config)

        # 读取配置并同步到各核心子系统
        self._load_settings()

        # ==================== 初始化指令处理器 ====================
        self.player_handlers = PlayerHandlers(self)
        self.monster_handlers = MonsterHandlers(self)
        self.battle_handlers = BattleHandlers(self)
        self.explore_handlers = ExploreHandlers(self)
        self.tower_handlers = TowerHandlers(self)
        self.pvp_handlers = PvpHandlers(self)

        # 注入双向依赖（避免循环引用）
        self.explore_handlers.set_battle_handlers(self.battle_handlers)
        self.battle_handlers.set_explore_handlers(self.explore_handlers)

        # ==================== 注册 AstrBot 面板内嵌 WebUI 接口 ====================
        self.admin_api = SpiritAdminAPI(self)
        self._register_web_apis()

        logger.info(f"[{PLUGIN_NAME}] v{PLUGIN_VERSION} 精灵对战插件加载成功！")

    def _register_web_apis(self) -> None:
        route_prefix = f"/{self.plugin_id}/"
        existing = getattr(self.context, "registered_web_apis", None)
        if isinstance(existing, list):
            existing[:] = [
                api for api in existing if not str(api[0]).startswith(route_prefix)
            ]
        if hasattr(self.context, "register_web_api"):
            self.admin_api.register(self.context, self.plugin_id)

    def _load_settings(self) -> None:
        """从 AstrBot 配置加载游戏设置并同步至核心子系统"""
        cfg = self.astrbot_config

        # 游戏基础设置
        game_settings = cfg.get("game_settings") if isinstance(cfg.get("game_settings"), dict) else {}
        self.stamina_recovery_minutes = _safe_int(game_settings.get("stamina_recovery_minutes"), 5, 1, 1440)
        self.max_stamina = _safe_int(game_settings.get("max_stamina"), 100, 10, 9999)
        self.max_team_size = _safe_int(game_settings.get("max_team_size"), 3, 1, 6)
        self.max_monster_capacity = _safe_int(game_settings.get("max_monster_capacity"), 100, 6, 9999)
        self.heal_cost = _safe_int(game_settings.get("heal_cost"), 100, 0, 1000000)
        self.heal_cost_per_level = _safe_int(game_settings.get("heal_cost_per_level"), 5, 0, 100000)
        self.battle_stamina_cost = _safe_int(game_settings.get("battle_stamina_cost"), 5, 0, 1000)
        self.tower_stamina_cost = _safe_int(game_settings.get("tower_stamina_cost"), 10, 0, 1000)

        # 每日签到奖励设置
        daily_reward = cfg.get("daily_reward") if isinstance(cfg.get("daily_reward"), dict) else {}
        self.daily_reward_enabled = bool(daily_reward.get("enabled", True))
        self.daily_coins_min = _safe_int(daily_reward.get("coins_min"), 100, 0, 10000000)
        self.daily_coins_max = _safe_int(daily_reward.get("coins_max"), 300, self.daily_coins_min, 10000000)
        self.daily_exp_min = _safe_int(daily_reward.get("exp_min"), 20, 0, 1000000)
        self.daily_exp_max = _safe_int(daily_reward.get("exp_max"), 50, self.daily_exp_min, 1000000)
        self.daily_stamina_reward = _safe_int(daily_reward.get("stamina_reward"), 30, 0, 9999)

        # 战斗与成长倍率
        battle_settings = cfg.get("battle_settings") if isinstance(cfg.get("battle_settings"), dict) else {}
        self.exp_multiplier = _safe_float(battle_settings.get("exp_multiplier"), 1.0, 0.1, 100.0)
        self.coin_multiplier = _safe_float(battle_settings.get("coin_multiplier"), 1.0, 0.1, 100.0)
        self.catch_rate_multiplier = _safe_float(battle_settings.get("catch_rate_multiplier"), 1.0, 0.1, 20.0)

        # 探索地图设置
        map_settings = cfg.get("map_settings") if isinstance(cfg.get("map_settings"), dict) else {}
        self.default_map_size = str(map_settings.get("default_map_size") or "medium")
        self.fog_of_war = bool(map_settings.get("fog_of_war", True))
        self.monster_encounter_rate = _safe_int(map_settings.get("monster_encounter_rate"), 30, 0, 100)
        self.treasure_rate = _safe_int(map_settings.get("treasure_rate"), 15, 0, 100)
        self.rare_encounter_rate = _safe_int(map_settings.get("rare_encounter_rate"), 5, 0, 100)

        # 调试设置
        debug = cfg.get("debug") if isinstance(cfg.get("debug"), dict) else {}
        self.debug_mode = bool(debug.get("enabled", False))
        self.show_damage_details = bool(debug.get("show_damage_details", False))
        self.show_hidden_cells = bool(debug.get("show_hidden_cells", False))
        self.auto_win = bool(debug.get("auto_win", False))

        # 同步到核心子系统
        self.player_manager.apply_settings(
            stamina_recovery_minutes=self.stamina_recovery_minutes,
            max_stamina=self.max_stamina,
            max_team_size=self.max_team_size,
            max_monster_capacity=self.max_monster_capacity,
        )
        self.world_manager.apply_settings(
            default_map_size=self.default_map_size,
            fog_of_war=self.fog_of_war,
            monster_encounter_rate=self.monster_encounter_rate,
            treasure_rate=self.treasure_rate,
            rare_encounter_rate=self.rare_encounter_rate,
        )
        self.battle_system.apply_settings(
            catch_rate_multiplier=self.catch_rate_multiplier,
            show_damage_details=self.show_damage_details,
            auto_win=self.auto_win,
        )

        if self.debug_mode:
            logger.info(f"[{PLUGIN_NAME}] 调试模式已启用")

    def _get_wake_prefixes(self, event: AstrMessageEvent | None = None) -> list[str]:
        """读取 AstrBot 全局唤醒前缀列表（如 ['/']）"""
        cfg = None
        get_cfg = getattr(self.context, "get_config", None)
        if callable(get_cfg):
            try:
                umo = getattr(event, "unified_msg_origin", None) if event is not None else None
                cfg = get_cfg(umo=umo) if umo else get_cfg()
            except TypeError:
                try:
                    cfg = get_cfg()
                except Exception:
                    cfg = None
            except Exception:
                cfg = None
        raw = cfg.get("wake_prefix") if isinstance(cfg, dict) else None
        if isinstance(raw, list):
            prefixes = [str(p) for p in raw if str(p)]
            if prefixes:
                return prefixes
        elif isinstance(raw, str) and raw:
            return [raw]
        return ["/"]

    def get_command_prefix(self, event: AstrMessageEvent | None = None) -> str:
        """获取当前用于展示的全局指令前缀（优先取本次事件触发的唤醒前缀）"""
        if event is not None:
            get_extra = getattr(event, "get_extra", None)
            if callable(get_extra):
                consumed = get_extra("_consumed_wake_prefix")
                if consumed:
                    return str(consumed)
        prefixes = self._get_wake_prefixes(event)
        return prefixes[0] if prefixes else "/"

    @property
    def game_action_prefix(self) -> str:
        """兼容属性：返回 AstrBot 当前全局指令前缀"""
        return self.get_command_prefix()

    def get_settings_dict(self) -> dict[str, Any]:
        """返回当前生效的运行时设置摘要（供管理面板展示）"""
        return {
            "stamina_recovery_minutes": self.stamina_recovery_minutes,
            "max_stamina": self.max_stamina,
            "max_team_size": self.max_team_size,
            "max_monster_capacity": self.max_monster_capacity,
            "heal_cost": self.heal_cost,
            "heal_cost_per_level": self.heal_cost_per_level,
            "battle_stamina_cost": self.battle_stamina_cost,
            "tower_stamina_cost": self.tower_stamina_cost,
            "daily_reward_enabled": self.daily_reward_enabled,
            "exp_multiplier": self.exp_multiplier,
            "coin_multiplier": self.coin_multiplier,
            "catch_rate_multiplier": self.catch_rate_multiplier,
            "default_map_size": self.default_map_size,
            "fog_of_war": self.fog_of_war,
            "command_prefix": self.get_command_prefix(),
            "debug_mode": self.debug_mode,
        }

    async def _guard(
        self, event: AstrMessageEvent, gen: AsyncIterator[Any], allow_in_battle: bool = True
    ) -> AsyncIterator[Any]:
        # 战斗中的队伍数据以战斗为准，此时改动精灵会被战斗结果覆盖
        if not allow_in_battle and self.battle_handlers.has_active_battle(event.get_sender_id()):
            await gen.aclose()
            yield event.plain_result("⚔️ 战斗中不能进行此操作，请先结束战斗或发送「精灵退出」")
            return
        try:
            async for item in gen:
                yield maybe_forward(event, item)
        except OverflowError:
            yield event.plain_result("❌ 输入数值过大，请缩小后重试")
        except Exception as exc:
            logger.error(f"[{PLUGIN_NAME}] 指令执行异常: {exc}", exc_info=True)
            yield event.plain_result("❌ 指令执行出错了，请检查参数或稍后重试")

    # ==================== 探索坐标移动（正则单指令） ====================

    @filter.regex(r"^[A-Ha-h][1-8]$")
    async def cmd_move_coord(self, event: AstrMessageEvent):
        """探索中移动到指定坐标（需带全局唤醒前缀，如 /A1、/B2）"""
        async for result in self._guard(event, self.explore_handlers.cmd_move_coord(event)):
            yield result

    # ==================== 基础指令 ====================

    @filter.command("精灵帮助", alias={"精灵菜单", "精灵指令"})
    async def cmd_help(self, event: AstrMessageEvent):
        """返回精灵对战指令帮助图片"""
        async for result in self._guard(event, self.player_handlers.cmd_help(event)):
            yield result

    @filter.command("精灵注册")
    async def cmd_start(self, event: AstrMessageEvent):
        """注册成为训练师"""
        async for result in self._guard(event, self.player_handlers.cmd_start(event)):
            yield result

    @filter.command("精灵状态")
    async def cmd_info(self, event: AstrMessageEvent):
        """查看个人训练师信息"""
        async for result in self._guard(event, self.player_handlers.cmd_info(event)):
            yield result

    @filter.command("精灵签到")
    async def cmd_sign(self, event: AstrMessageEvent):
        """每日签到领取补给"""
        async for result in self._guard(event, self.player_handlers.cmd_sign(event)):
            yield result

    @filter.command("精灵治疗")
    async def cmd_heal(self, event: AstrMessageEvent):
        """治疗所有精灵"""
        async for result in self._guard(event, self.player_handlers.cmd_heal(event), allow_in_battle=False):
            yield result

    @filter.command("精灵排行", alias={"精灵排行榜"})
    async def cmd_rank(self, event: AstrMessageEvent, rank_type: str = "胜场"):
        """查看全服排行榜"""
        async for result in self._guard(event, self.player_handlers.cmd_rank(event, rank_type)):
            yield result

    # ==================== 精灵管理指令 ====================

    @filter.command("精灵背包")
    async def cmd_bag(self, event: AstrMessageEvent, category: str = ""):
        """查看精灵与物品背包（支持筛选：精灵 / 物品）"""
        async for result in self._guard(event, self.monster_handlers.cmd_bag(event, category)):
            yield result

    @filter.command("精灵详情")
    async def cmd_detail(self, event: AstrMessageEvent, target: GreedyStr):
        """不填查看自己的全部精灵；填序号、名称或昵称查看详情，也可查道具、技能或首领"""
        async for result in self._guard(event, self.monster_handlers.cmd_detail(event, target)):
            yield result

    @filter.command("精灵学习")
    async def cmd_learn(self, event: AstrMessageEvent, index: int = 0, skill_name: str = "", slot: int = 0):
        """查看可学习的技能，学习或替换技能"""
        async for result in self._guard(
            event, self.monster_handlers.cmd_learn(event, index, skill_name, slot), allow_in_battle=False
        ):
            yield result

    @filter.command("精灵队伍")
    async def cmd_team(self, event: AstrMessageEvent):
        """查看战斗队伍"""
        async for result in self._guard(event, self.monster_handlers.cmd_team(event)):
            yield result

    @filter.command("精灵上阵")
    async def cmd_deploy(self, event: AstrMessageEvent, index: int = 0):
        """从背包上阵精灵到队伍"""
        async for result in self._guard(event, self.monster_handlers.cmd_deploy(event, index), allow_in_battle=False):
            yield result

    @filter.command("精灵下阵")
    async def cmd_withdraw(self, event: AstrMessageEvent, position: int = 0):
        """将精灵从队伍移回背包"""
        async for result in self._guard(event, self.monster_handlers.cmd_withdraw(event, position), allow_in_battle=False):
            yield result

    @filter.command("精灵进化")
    async def cmd_evolve(self, event: AstrMessageEvent, index: int = 0):
        """进化精灵"""
        async for result in self._guard(event, self.monster_handlers.cmd_evolve(event, index), allow_in_battle=False):
            yield result

    @filter.command("精灵改名")
    async def cmd_rename(self, event: AstrMessageEvent, args: GreedyStr):
        """给精灵起昵称"""
        index, _, new_name = args.partition(" ")
        async for result in self._guard(event, self.monster_handlers.cmd_rename(event, _safe_int(index, 0), new_name), allow_in_battle=False):
            yield result

    @filter.command("精灵放生")
    async def cmd_release(self, event: AstrMessageEvent, index: int = 0):
        """放生精灵"""
        async for result in self._guard(event, self.monster_handlers.cmd_release(event, index), allow_in_battle=False):
            yield result

    # ==================== 冒险与战斗指令 ====================

    @filter.command("精灵区域")
    async def cmd_regions(self, event: AstrMessageEvent):
        """查看可探索区域"""
        async for result in self._guard(event, self.explore_handlers.cmd_regions(event)):
            yield result

    @filter.command("精灵探索")
    async def cmd_explore(self, event: AstrMessageEvent, region_name: str = ""):
        """探索区域"""
        async for result in self._guard(event, self.explore_handlers.cmd_explore(event, region_name)):
            yield result

    @filter.command("精灵地图")
    async def cmd_map(self, event: AstrMessageEvent):
        """查看当前探索地图"""
        async for result in self._guard(event, self.explore_handlers.cmd_map(event)):
            yield result

    @filter.command("精灵战斗")
    async def cmd_battle(self, event: AstrMessageEvent):
        """发起快速野外战斗"""
        async for result in self._guard(event, self.battle_handlers.cmd_battle(event)):
            yield result

    @filter.command("精灵爬塔")
    async def cmd_tower(self, event: AstrMessageEvent, action: str = ""):
        """查看无尽塔下一层并领取每日补给，填「挑战」开始挑战"""
        async for result in self._guard(event, self.tower_handlers.cmd_tower(event, action)):
            yield result

    @filter.command("精灵切磋")
    async def cmd_pvp(self, event: AstrMessageEvent, args: GreedyStr):
        """@玩家 发起切磋，或填「接受」「拒绝」回应邀请"""
        async for result in self._guard(event, self.pvp_handlers.cmd_pvp(event, args)):
            yield result

    @filter.command("精灵退出")
    async def cmd_exit(self, event: AstrMessageEvent):
        """战斗中退出当前战斗，探索中结算并离开地图"""
        async for result in self._guard(event, self.explore_handlers.cmd_exit(event)):
            yield result

    # ==================== 战斗内操作指令 ====================

    @filter.command("精灵技能")
    async def cmd_battle_skill(self, event: AstrMessageEvent, skill_index: int = 0):
        """战斗中释放对应序号（1~4）的技能"""
        async for result in self._guard(event, self.battle_handlers.cmd_battle_skill(event, skill_index)):
            yield result

    @filter.command("精灵捕捉")
    async def cmd_battle_catch(self, event: AstrMessageEvent, ball_name: str = ""):
        """战斗中查看可用精灵球或投球捕捉野生精灵"""
        async for result in self._guard(event, self.battle_handlers.cmd_battle_catch(event, ball_name)):
            yield result

    @filter.command("精灵道具")
    async def cmd_battle_item(self, event: AstrMessageEvent, item_name: str = ""):
        """战斗中查看或使用药水等战斗道具"""
        async for result in self._guard(event, self.battle_handlers.cmd_battle_item(event, item_name)):
            yield result

    @filter.command("精灵切换")
    async def cmd_battle_switch(self, event: AstrMessageEvent, position: int = 0):
        """战斗中查看或切换出战精灵"""
        async for result in self._guard(event, self.battle_handlers.cmd_battle_switch(event, position)):
            yield result

    # ==================== 商店与物品指令 ====================

    @filter.command("精灵商店")
    async def cmd_shop(self, event: AstrMessageEvent, category: str = ""):
        """查看商店"""
        async for result in self._guard(event, self.player_handlers.cmd_shop(event, category)):
            yield result

    @filter.command("精灵购买")
    async def cmd_buy(self, event: AstrMessageEvent, item_name: str = "", amount: int = 1):
        """购买物品"""
        async for result in self._guard(event, self.player_handlers.cmd_buy(event, item_name, amount)):
            yield result

    @filter.command("精灵出售")
    async def cmd_sell(self, event: AstrMessageEvent, item_name: str = "", amount: int = 1):
        """出售物品"""
        async for result in self._guard(event, self.player_handlers.cmd_sell(event, item_name, amount)):
            yield result

    @filter.command("精灵使用")
    async def cmd_use_item(self, event: AstrMessageEvent, item_name: str = "", target: int = 1, extra: str = ""):
        """使用物品"""
        async for result in self._guard(event, self.player_handlers.cmd_use_item(event, item_name, target, extra)):
            yield result

    # ==================== 生命周期 ====================

    async def terminate(self):
        """插件卸载时清理资源"""
        if hasattr(self, "battle_handlers"):
            self.battle_handlers.clear_all_battles()
        if hasattr(self, "world_manager"):
            self.world_manager.clear_all_active_maps()
        if hasattr(self, "db"):
            self.db.close()
        logger.info(f"[{PLUGIN_NAME}] 精灵对战插件已安全卸载")
