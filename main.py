"""精灵对战插件主入口（AstrBot v4.30+ 规范，全指令统一「精灵」前缀、内嵌 WebUI 管理面板）。"""

from __future__ import annotations

from pathlib import Path
from typing import Any, AsyncIterator

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, StarTools
from astrbot.core.star.filter.event_message_type import EventMessageType

from .core import BattleSystem, ConfigManager, PlayerManager, WorldManager
from .database import Database
from .handlers import BattleHandlers, ExploreHandlers, MonsterHandlers, PlayerHandlers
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
        self.battle_stamina_cost = _safe_int(game_settings.get("battle_stamina_cost"), 5, 0, 1000)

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
        self.battle_timeout = _safe_int(battle_settings.get("battle_timeout"), 180, 30, 3600)
        self.explore_timeout = _safe_int(battle_settings.get("explore_timeout"), 300, 30, 7200)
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
            "battle_stamina_cost": self.battle_stamina_cost,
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
        self, event: AstrMessageEvent, gen: AsyncIterator[Any]
    ) -> AsyncIterator[Any]:
        try:
            async for item in gen:
                yield item
        except OverflowError:
            yield event.plain_result("❌ 输入数值过大，请缩小后重试")
        except Exception as exc:
            logger.error(f"[{PLUGIN_NAME}] 指令执行异常: {exc}", exc_info=True)
            yield event.plain_result("❌ 指令执行出错了，请检查参数或稍后重试")

    # ==================== 探索/战斗内快捷操作（复用 AstrBot 全局指令前缀） ====================

    @filter.event_message_type(EventMessageType.ALL, priority=1)
    async def handle_game_action(self, event: AstrMessageEvent):
        """
        处理探索/战斗内的快捷操作消息（直接复用 AstrBot 全局指令唤醒机制）。
        仅精确匹配当前状态的合法动作词，非动作词一律放行，不干扰其他指令或正常聊天。
        """
        msg = event.message_str.strip()
        if not msg:
            return

        is_wake = bool(
            getattr(event, "is_at_or_wake_command", False)
            or getattr(event, "is_wake", False)
        )

        # AstrBot WakingCheckStage 会先将全局 wake_prefix 剥离并置 is_at_or_wake_command=True；
        # 若事件尚未剥离前缀（如测试或特定适配器），按全局前缀列表兼容匹配并剥离。
        action = msg
        prefixes = self._get_wake_prefixes(event)
        matched_prefix = ""
        for p in prefixes:
            if p and msg.startswith(p):
                matched_prefix = p
                break

        if not is_wake:
            if not matched_prefix:
                return
            action = msg[len(matched_prefix):].strip()
        elif matched_prefix:
            get_extra = getattr(event, "get_extra", None)
            consumed = get_extra("_consumed_wake_prefix") if callable(get_extra) else None
            if not consumed:
                action = msg[len(matched_prefix):].strip()

        if not action:
            return

        user_id = event.get_sender_id()
        if not await self.db.async_player_exists(user_id):
            return

        state, state_data = await self.db.async_get_game_state(user_id)
        if not state:
            return

        if state == "exploring":
            if not self.explore_handlers.is_explore_action(user_id, action):
                return
            async for result in self._guard(
                event, self.explore_handlers.handle_explore_action(event, user_id, action, state_data)
            ):
                yield result
            event.stop_event()
        elif state == "battling":
            if not self.battle_handlers.is_battle_action(action):
                return
            async for result in self._guard(
                event, self.battle_handlers.handle_battle_action(event, user_id, action, state_data)
            ):
                yield result
            event.stop_event()

    # ==================== 基础指令 ====================

    @filter.command("精灵帮助", alias={"精灵菜单", "精灵指令"})
    async def cmd_help(self, event: AstrMessageEvent):
        """显示精灵对战帮助信息"""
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
        async for result in self._guard(event, self.player_handlers.cmd_heal(event)):
            yield result

    @filter.command("精灵排行", alias={"精灵排行榜"})
    async def cmd_rank(self, event: AstrMessageEvent, rank_type: str = "胜场"):
        """查看全服排行榜"""
        async for result in self._guard(event, self.player_handlers.cmd_rank(event, rank_type)):
            yield result

    # ==================== 精灵管理指令 ====================

    @filter.command("精灵背包")
    async def cmd_bag(self, event: AstrMessageEvent):
        """查看精灵背包"""
        async for result in self._guard(event, self.monster_handlers.cmd_bag(event)):
            yield result

    @filter.command("精灵详情")
    async def cmd_detail(self, event: AstrMessageEvent, index: int = 1):
        """查看精灵详情"""
        async for result in self._guard(event, self.monster_handlers.cmd_detail(event, index)):
            yield result

    @filter.command("精灵队伍")
    async def cmd_team(self, event: AstrMessageEvent):
        """查看战斗队伍"""
        async for result in self._guard(event, self.monster_handlers.cmd_team(event)):
            yield result

    @filter.command("精灵上阵")
    async def cmd_deploy(self, event: AstrMessageEvent, index: int = 0):
        """从背包上阵精灵到队伍"""
        async for result in self._guard(event, self.monster_handlers.cmd_deploy(event, index)):
            yield result

    @filter.command("精灵下阵")
    async def cmd_withdraw(self, event: AstrMessageEvent, position: int = 0):
        """将精灵从队伍移回背包"""
        async for result in self._guard(event, self.monster_handlers.cmd_withdraw(event, position)):
            yield result

    @filter.command("精灵进化")
    async def cmd_evolve(self, event: AstrMessageEvent, index: int = 0):
        """进化精灵"""
        async for result in self._guard(event, self.monster_handlers.cmd_evolve(event, index)):
            yield result

    @filter.command("精灵改名")
    async def cmd_rename(self, event: AstrMessageEvent, index: int = 0, *name_parts):
        """给精灵起昵称"""
        async for result in self._guard(event, self.monster_handlers.cmd_rename(event, index, *name_parts)):
            yield result

    @filter.command("精灵放生")
    async def cmd_release(self, event: AstrMessageEvent, index: int = 0):
        """放生精灵"""
        async for result in self._guard(event, self.monster_handlers.cmd_release(event, index)):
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

    @filter.command("精灵离开")
    async def cmd_leave(self, event: AstrMessageEvent):
        """离开当前探索或退出战斗"""
        async for result in self._guard(event, self.explore_handlers.cmd_leave(event)):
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

    @filter.command("精灵物品")
    async def cmd_items(self, event: AstrMessageEvent):
        """查看背包物品"""
        async for result in self._guard(event, self.player_handlers.cmd_items(event)):
            yield result

    @filter.command("精灵使用")
    async def cmd_use_item(self, event: AstrMessageEvent, item_name: str = "", target: int = 1):
        """使用物品"""
        async for result in self._guard(event, self.player_handlers.cmd_use_item(event, item_name, target)):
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
