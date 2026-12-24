"""精灵对战插件主入口（AstrBot v4.30+ 规范，全指令统一「精灵」前缀、内嵌 WebUI 管理面板）。"""

from __future__ import annotations

import asyncio
from contextlib import aclosing
from pathlib import Path
from typing import Any, AsyncIterator
from weakref import WeakValueDictionary

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, StarTools
from astrbot.core.star.filter.command import GreedyStr

from .core import BattleSystem, ConfigManager, PlayerManager
from .core.forward import maybe_forward
from .database import Database
from .handlers import (
    BattleHandlers,
    MonsterHandlers,
    PlayerHandlers,
    PvpHandlers,
    TowerHandlers,
)
from .webui import SpiritAdminAPI

PLUGIN_NAME = "astrbot_plugin_spirit"
PLUGIN_VERSION = "1.0.1"
LOCK_TIMEOUT = 60  # 等待同一玩家上一条指令的最长秒数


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
            self.db.rename_item("钻石月卡", "每日钻石礼包")
            self.db.rename_item("钻石礼包小", "钻石礼包")
            self.db.rename_item("钻石礼包大", "钻石大礼包")
        # 战斗只存在于内存，重启或重载后清掉遗留的「战斗中」标记
        self.db.clear_all_game_states()
        self._player_locks: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()
        self.player_manager = PlayerManager(self.db, self.game_config)
        self.battle_system = BattleSystem(self.game_config, self.player_manager)

        # 读取配置并同步到各核心子系统
        self._load_settings()

        # ==================== 初始化指令处理器 ====================
        self.player_handlers = PlayerHandlers(self)
        self.monster_handlers = MonsterHandlers(self)
        self.battle_handlers = BattleHandlers(self)
        self.tower_handlers = TowerHandlers(self)
        self.pvp_handlers = PvpHandlers(self)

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
        self.free_heals = _safe_int(game_settings.get("free_heals"), 3, 0, 1000)
        self.train_stamina_cost = _safe_int(game_settings.get("train_stamina_cost"), 10, 0, 1000)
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

        # 无尽塔设置：胜利后遇到宝箱与事件的概率
        tower_settings = cfg.get("tower_settings") if isinstance(cfg.get("tower_settings"), dict) else {}
        self.treasure_rate = _safe_int(tower_settings.get("treasure_rate"), 40, 0, 100)
        self.rare_treasure_rate = _safe_int(tower_settings.get("rare_treasure_rate"), 10, 0, 100)
        self.event_rate = _safe_int(tower_settings.get("event_rate"), 20, 0, 100)

        # 调试设置
        debug = cfg.get("debug") if isinstance(cfg.get("debug"), dict) else {}
        self.debug_mode = bool(debug.get("enabled", False))
        self.show_damage_details = bool(debug.get("show_damage_details", False))
        self.auto_win = bool(debug.get("auto_win", False))

        # 同步到核心子系统
        self.player_manager.apply_settings(
            stamina_recovery_minutes=self.stamina_recovery_minutes,
            max_stamina=self.max_stamina,
            max_team_size=self.max_team_size,
            max_monster_capacity=self.max_monster_capacity,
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
            "free_heals": self.free_heals,
            "train_stamina_cost": self.train_stamina_cost,
            "tower_stamina_cost": self.tower_stamina_cost,
            "daily_reward_enabled": self.daily_reward_enabled,
            "exp_multiplier": self.exp_multiplier,
            "coin_multiplier": self.coin_multiplier,
            "catch_rate_multiplier": self.catch_rate_multiplier,
            "treasure_rate": self.treasure_rate,
            "rare_treasure_rate": self.rare_treasure_rate,
            "event_rate": self.event_rate,
            "command_prefix": self.get_command_prefix(),
            "debug_mode": self.debug_mode,
        }

    def player_lock(self, user_id: str) -> asyncio.Lock:
        """每位玩家一把锁：同一玩家的指令与后台修改依次执行，避免重复结算或互相覆盖"""
        lock = self._player_locks.get(user_id)
        if lock is None:
            lock = self._player_locks[user_id] = asyncio.Lock()
        return lock

    async def _guard(
        self, event: AstrMessageEvent, gen: AsyncIterator[Any], allow_in_battle: bool = True, serial: bool = True
    ) -> AsyncIterator[Any]:
        """执行指令并统一处理排队、长文本转发与异常；serial=False 的指令自行加锁"""
        if not serial:
            async for item in self._run(event, gen, allow_in_battle):
                yield item
            return
        lock = self.player_lock(event.get_sender_id())
        try:
            await asyncio.wait_for(lock.acquire(), LOCK_TIMEOUT)
        except TimeoutError:
            yield event.plain_result("⏳ 上一条指令还没有处理完，请稍后再试")
            return
        try:
            async for item in self._run(event, gen, allow_in_battle):
                yield item
        finally:
            lock.release()

    async def _run(
        self, event: AstrMessageEvent, gen: AsyncIterator[Any], allow_in_battle: bool
    ) -> AsyncIterator[Any]:
        # 战斗中的队伍数据以战斗为准，此时改动精灵会被战斗结果覆盖
        if not allow_in_battle and self.battle_handlers.has_active_battle(event.get_sender_id()):
            yield event.plain_result("⚔️ 战斗中不能进行此操作，请先结束战斗或发送「精灵退出」")
            return
        try:
            async with aclosing(gen):
                async for item in gen:
                    yield maybe_forward(event, item)
        except OverflowError:
            yield event.plain_result("❌ 输入数值过大，请缩小后重试")
        except Exception as exc:
            logger.error(f"[{PLUGIN_NAME}] 指令执行异常: {exc}", exc_info=True)
            yield event.plain_result("❌ 指令执行出错了，请检查参数或稍后重试")

    # ==================== 基础指令 ====================

    @filter.command("精灵帮助", alias={"精灵菜单", "精灵指令"})
    async def cmd_help(self, event: AstrMessageEvent):
        """返回精灵对战指令帮助图片"""
        async for result in self._guard(event, self.player_handlers.cmd_help(event)):
            yield result

    @filter.command("精灵注册")
    async def cmd_start(self, event: AstrMessageEvent):
        """注册成为训练师"""
        async for result in self._guard(event, self.player_handlers.cmd_start(event), serial=False):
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
        """[胜场|等级|金币|钻石|精灵|爬塔|切磋]，查看排行榜，默认按胜场"""
        async for result in self._guard(event, self.player_handlers.cmd_rank(event, rank_type)):
            yield result

    # ==================== 精灵管理指令 ====================

    @filter.command("精灵背包")
    async def cmd_bag(self, event: AstrMessageEvent, category: str = ""):
        """[精灵|物品]，查看背包，不填显示全部"""
        async for result in self._guard(event, self.monster_handlers.cmd_bag(event, category)):
            yield result

    @filter.command("精灵详情")
    async def cmd_detail(self, event: AstrMessageEvent, target: GreedyStr):
        """[序号|名称|昵称]，查看精灵、道具、技能或首领，不填列出自己的精灵"""
        async for result in self._guard(event, self.monster_handlers.cmd_detail(event, target)):
            yield result

    @filter.command("精灵学习")
    async def cmd_learn(self, event: AstrMessageEvent, index: int = 0, skill_name: str = "", slot: int = 0):
        """<精灵序号> [技能] [替换位置]，学习或替换技能，只填序号查看可学技能"""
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
        """<背包序号>，让精灵加入战斗队伍"""
        async for result in self._guard(event, self.monster_handlers.cmd_deploy(event, index), allow_in_battle=False):
            yield result

    @filter.command("精灵下阵")
    async def cmd_withdraw(self, event: AstrMessageEvent, position: int = 0):
        """<队伍位置>，将精灵移回背包"""
        async for result in self._guard(event, self.monster_handlers.cmd_withdraw(event, position), allow_in_battle=False):
            yield result

    @filter.command("精灵进化")
    async def cmd_evolve(self, event: AstrMessageEvent, index: int = 0):
        """[精灵序号]，进化精灵，不填查看可进化的精灵"""
        async for result in self._guard(event, self.monster_handlers.cmd_evolve(event, index), allow_in_battle=False):
            yield result

    @filter.command("精灵改名")
    async def cmd_rename(self, event: AstrMessageEvent, args: GreedyStr):
        """<精灵序号> <昵称>，给精灵起昵称"""
        index, _, new_name = args.partition(" ")
        async for result in self._guard(event, self.monster_handlers.cmd_rename(event, _safe_int(index, 0), new_name), allow_in_battle=False):
            yield result

    @filter.command("精灵放生")
    async def cmd_release(self, event: AstrMessageEvent, index: int = 0):
        """<精灵序号>，放生精灵"""
        async for result in self._guard(event, self.monster_handlers.cmd_release(event, index), allow_in_battle=False):
            yield result

    # ==================== 冒险与战斗指令 ====================

    @filter.command("精灵历练")
    async def cmd_battle(self, event: AstrMessageEvent, option: str = "", times: str = ""):
        """[属性] [次数]，与等级相近的野生精灵战斗，填次数自动连打"""
        async for result in self._guard(event, self.battle_handlers.cmd_battle(event, option, times)):
            yield result

    @filter.command("精灵爬塔")
    async def cmd_tower(self, event: AstrMessageEvent, floor: str = "", times: str = ""):
        """[层数] [次数]，不填挑战下一层；填层数重打已通过的层，再填次数自动连打"""
        async for result in self._guard(event, self.tower_handlers.cmd_tower(event, floor, times)):
            yield result

    @filter.command("精灵切磋")
    async def cmd_pvp(self, event: AstrMessageEvent, args: GreedyStr):
        """<@玩家|接受|拒绝>，发起或回应切磋"""
        async for result in self._guard(event, self.pvp_handlers.cmd_pvp(event, args)):
            yield result

    @filter.command("精灵退出")
    async def cmd_exit(self, event: AstrMessageEvent):
        """退出当前战斗，切磋中视为认输"""
        async for result in self._guard(event, self.battle_handlers.cmd_exit(event)):
            yield result

    # ==================== 战斗内操作指令 ====================

    @filter.command("精灵技能")
    async def cmd_battle_skill(self, event: AstrMessageEvent, skill_index: int = 0):
        """<1~4>，战斗中使用对应序号的技能"""
        async for result in self._guard(event, self.battle_handlers.cmd_battle_skill(event, skill_index)):
            yield result

    @filter.command("精灵自动战斗")
    async def cmd_auto_battle(self, event: AstrMessageEvent):
        """自动出招，把当前的爬塔或历练战斗打到结束"""
        async for result in self._guard(event, self.battle_handlers.cmd_auto_battle(event)):
            yield result

    @filter.command("精灵捕捉")
    async def cmd_battle_catch(self, event: AstrMessageEvent, ball_name: str = ""):
        """[精灵球名]，战斗中捕捉野生精灵，不填查看可用的精灵球"""
        async for result in self._guard(event, self.battle_handlers.cmd_battle_catch(event, ball_name)):
            yield result

    @filter.command("精灵道具")
    async def cmd_battle_item(self, event: AstrMessageEvent, item_name: str = ""):
        """[物品名]，战斗中使用道具，不填查看可用的道具"""
        async for result in self._guard(event, self.battle_handlers.cmd_battle_item(event, item_name)):
            yield result

    @filter.command("精灵切换")
    async def cmd_battle_switch(self, event: AstrMessageEvent, position: int = 0):
        """[序号]，战斗中切换精灵，不填查看可切换的精灵"""
        async for result in self._guard(event, self.battle_handlers.cmd_battle_switch(event, position)):
            yield result

    # ==================== 商店与物品指令 ====================

    @filter.command("精灵商店")
    async def cmd_shop(self, event: AstrMessageEvent, category: str = ""):
        """[分类]，查看商店，分类如 精灵球、药水、进化石"""
        async for result in self._guard(event, self.player_handlers.cmd_shop(event, category)):
            yield result

    @filter.command("精灵购买")
    async def cmd_buy(self, event: AstrMessageEvent, item_name: str = "", amount: int = 1):
        """<物品名> [数量]，购买物品"""
        async for result in self._guard(event, self.player_handlers.cmd_buy(event, item_name, amount)):
            yield result

    @filter.command("精灵出售")
    async def cmd_sell(self, event: AstrMessageEvent, item_name: str = "", amount: int = 1):
        """<物品名> [数量]，出售物品换取金币"""
        async for result in self._guard(event, self.player_handlers.cmd_sell(event, item_name, amount)):
            yield result

    @filter.command("精灵使用")
    async def cmd_use_item(self, event: AstrMessageEvent, item_name: str = "", target: int = 1, extra: str = ""):
        """<物品名> [精灵序号] [属性|技能位置]，使用物品，最后一项仅部分养成道具需要"""
        async for result in self._guard(event, self.player_handlers.cmd_use_item(event, item_name, target, extra)):
            yield result

    # ==================== 生命周期 ====================

    async def terminate(self):
        """插件卸载时清理资源"""
        if hasattr(self, "battle_handlers"):
            self.battle_handlers.clear_all_battles()
        if hasattr(self, "db"):
            self.db.close()
        logger.info(f"[{PLUGIN_NAME}] 精灵对战插件已安全卸载")
