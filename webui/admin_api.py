"""精灵世界插件的 AstrBot v4.30 内嵌管理面板后端接口。

页面位于 ``views/dashboard``，由 AstrBot 以受限 iframe 加载，通过
``window.AstrBotPluginView`` bridge 调用本模块注册的接口。登录鉴权由 AstrBot
宿主面板统一负责，不再开放独立端口或聊天管理员指令。
"""

from __future__ import annotations

import dataclasses
import inspect
import json
import math
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Callable, Dict, List, Optional

from astrbot.api import logger

from ..core import tower
from ..core.monster import MonsterInstance

MAX_SAFE_INT = 10 ** 12

CONFIG_LABELS = {
    "monsters": "精灵图鉴",
    "skills": "技能库",
    "bosses": "无尽塔首领",
    "items": "商店与道具",
    "natures": "性格配置",
    "types": "属性克制",
    "weathers": "动态天气",
    "catch_config": "捕捉参数",
}

STAT_KEYS = ("hp", "attack", "defense", "sp_attack", "sp_defense", "speed")


class ApiError(Exception):
    """可直接展示给管理员的业务错误。"""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def to_jsonable(value: Any) -> Any:
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {k: to_jsonable(v) for k, v in dataclasses.asdict(value).items()}
    if isinstance(value, dict):
        return {str(k): to_jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [to_jsonable(v) for v in value]
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    return value


def _blank(v: Any) -> bool:
    return v is None or (isinstance(v, str) and v.strip() == "")


def _int(
    value: Any,
    label: str,
    *,
    default: Any = ...,
    minimum: Optional[int] = None,
    maximum: Optional[int] = MAX_SAFE_INT,
) -> int:
    if _blank(value):
        if default is not ...:
            return default
        raise ApiError(f"请填写{label}")
    if isinstance(value, bool):
        raise ApiError(f"{label}必须是整数")
    try:
        num = Decimal(str(value))
        if not num.is_finite() or num != num.to_integral_value():
            raise ValueError
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ApiError(f"{label}必须是整数") from exc
    iv = int(num)
    if minimum is not None and iv < minimum:
        raise ApiError(f"{label}不能小于 {minimum}")
    if maximum is not None and iv > maximum:
        raise ApiError(f"{label}不能大于 {maximum}")
    if iv < -MAX_SAFE_INT or iv > MAX_SAFE_INT:
        raise ApiError(f"{label}超出安全整数范围")
    return iv


def _float(
    value: Any,
    label: str,
    *,
    default: Any = ...,
    minimum: Optional[float] = None,
    maximum: Optional[float] = None,
) -> float:
    if _blank(value):
        if default is not ...:
            return default
        raise ApiError(f"请填写{label}")
    if isinstance(value, bool):
        raise ApiError(f"{label}必须是数字")
    try:
        num = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ApiError(f"{label}必须是数字") from exc
    if not math.isfinite(num):
        raise ApiError(f"{label}必须是有限数字")
    if minimum is not None and num < minimum:
        raise ApiError(f"{label}不能小于 {minimum}")
    if maximum is not None and num > maximum:
        raise ApiError(f"{label}不能大于 {maximum}")
    return num


def _bool(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "on", "yes")
    return bool(value)


def _text(value: Any, label: str = "", *, required: bool = False, max_len: int = 500) -> str:
    txt = "" if value is None else str(value).strip()
    if not txt and required:
        raise ApiError(f"请填写{label}")
    if len(txt) > max_len:
        raise ApiError(f"{label}不能超过 {max_len} 个字符")
    return txt


def _str_list(value: Any) -> List[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(x).strip() for x in value if str(x).strip()]
    if isinstance(value, str):
        parts = value.replace("，", ",").replace("\n", ",").split(",")
        return [p.strip() for p in parts if p.strip()]
    return []


def _parse_json_field(value: Any, label: str, expected_type: type, default: Any) -> Any:
    if _blank(value):
        return default
    if isinstance(value, expected_type):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError as exc:
            raise ApiError(f"{label} JSON 格式无效：{exc.msg}") from exc
        if not isinstance(parsed, expected_type):
            raise ApiError(f"{label}格式不正确")
        return parsed
    raise ApiError(f"{label}格式不正确")


def _dict_list(value: Any, label: str, key: str) -> List[dict]:
    """解析 JSON 对象数组，每项都必须含有 key"""
    rows = _parse_json_field(value, label, list, [])
    if not all(isinstance(row, dict) and row.get(key) for row in rows):
        raise ApiError(f"{label}的每一项都必须是含有 {key} 的对象")
    return rows


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class SpiritAdminAPI:
    """精灵世界面板管理后端接口"""

    def __init__(self, plugin: Any):
        self.plugin = plugin

    @property
    def p(self):
        return self.plugin

    def routes(self) -> List[tuple]:
        return [
            ("meta", "GET", self.meta, "面板元数据"),
            ("overview", "GET", self.overview, "系统总览"),
            # 玩家管理
            ("players", "GET", self.players_list, "玩家列表"),
            ("players/detail", "GET", self.player_detail, "玩家详情"),
            ("players/create", "POST", self.player_create, "新建玩家"),
            ("players/update", "POST", self.player_update, "编辑玩家"),
            ("players/adjust", "POST", self.player_adjust, "快捷调整资源"),
            ("players/reset-state", "POST", self.player_reset_state, "强制重置战斗状态"),
            ("players/delete", "POST", self.player_delete, "删除玩家"),
            # 玩家二级资产管理（精灵、道具、首领记录）
            ("players/assets", "GET", self.player_assets, "玩家精灵与背包资产"),
            ("players/monsters/give", "POST", self.player_monster_give, "发放精灵"),
            ("players/monsters/update", "POST", self.player_monster_update, "编辑精灵实例"),
            ("players/monsters/heal", "POST", self.player_monsters_heal, "治疗该玩家全部精灵"),
            ("players/monsters/delete", "POST", self.player_monster_delete, "移除精灵实例"),
            ("players/items/set", "POST", self.player_item_set, "调整玩家道具"),
            ("players/boss-records/delete", "POST", self.player_boss_record_delete, "清除首领通关记录"),
            # 游戏静态配置全 CRUD（热生效）
            ("config/list", "GET", self.config_list, "查询游戏配置列表"),
            ("config/save", "POST", self.config_save, "保存游戏配置条目"),
            ("config/delete", "POST", self.config_delete, "删除游戏配置条目"),
            ("config/catch/save", "POST", self.config_catch_save, "保存捕捉系统参数"),
            # 排行榜
            ("rankings", "GET", self.rankings, "全服排行榜"),
            # 全服福利与运维操作
            ("broadcast/currency", "POST", self.broadcast_currency, "全服发放或扣除资源"),
            ("broadcast/item", "POST", self.broadcast_item, "全服发放道具"),
            ("ops/heal-all", "POST", self.ops_heal_all, "全服治疗全部精灵"),
            ("ops/clear-states", "POST", self.ops_clear_states, "清理全部活跃会话状态"),
            ("ops/reload", "POST", self.ops_reload, "热重载全部配置文件"),
            ("ops/sync-defaults", "POST", self.ops_sync_defaults, "同步默认新增配置"),
            ("ops/reset-config", "POST", self.ops_reset_config, "重置单个配置文件"),
        ]

    def register(self, context: Any, plugin_name: str) -> None:
        for endpoint, method, fn, desc in self.routes():
            context.register_web_api(
                f"/{plugin_name}/{endpoint}",
                self._wrap(fn, method),
                [method],
                f"精灵管理：{desc}",
            )

    def _wrap(self, fn: Callable, method: str) -> Callable:
        async def handler(**_path_params):
            from astrbot.api.web import error_response, json_response, request

            query = {key: value for key, value in request.query.items()}
            body = await request.json(default={}) if method == "POST" else {}
            if not isinstance(body, dict):
                return error_response("请求体必须是 JSON 对象")
            try:
                result = await self.call(fn, query, body)
            except ApiError as exc:
                return error_response(str(exc), status_code=exc.status)
            except Exception as exc:  # pragma: no cover
                logger.error(f"[精灵管理] 接口 {fn.__name__} 异常: {exc}", exc_info=True)
                return error_response(f"服务器内部错误：{exc}", status_code=500)
            return json_response(result)

        handler.__name__ = f"spirit_admin_{fn.__name__}"
        return handler

    async def call(
        self, fn: Callable, query: Optional[dict] = None, body: Optional[dict] = None
    ) -> Any:
        async def run() -> Any:
            result = fn(query or {}, body or {})
            return await result if inspect.isawaitable(result) else result

        # 修改某位玩家时与其游戏指令排队执行，避免互相覆盖
        uid = _text((body or {}).get("user_id"))
        if not uid:
            return to_jsonable(await run())
        async with self.p.player_lock(uid):
            return to_jsonable(await run())

    def _require_idle(self, uid: str) -> None:
        """战斗中的精灵数据以战斗为准，此时的修改会被战斗结果覆盖"""
        if self.p.battle_handlers.has_active_battle(uid):
            raise ApiError("该玩家正在战斗中，请先重置其战斗状态再修改精灵")

    # ==================== Meta & Overview ====================

    async def meta(self, _query: dict, _body: dict) -> dict:
        cfg = self.p.game_config
        return {
            "plugin_id": self.p.plugin_id,
            "version": self.p.version,
            "settings": self.p.get_settings_dict(),
            "types": list(cfg.types.values()),
            "natures": list(cfg.natures.values()),
            "weathers": list(cfg.weathers.values()),
            "bosses": [
                {"id": k, "name": v.get("name", k)}
                for k, v in cfg.bosses.items()
            ],
            "monsters": [
                {"id": k, "name": v.get("name", k), "rarity": v.get("rarity", 1), "types": v.get("types", [])}
                for k, v in cfg.monsters.items()
            ],
            "skills": [
                {"id": k, "name": v.get("name", k), "type": v.get("type", "normal")}
                for k, v in cfg.skills.items()
            ],
            "items": [
                {
                    "id": k,
                    "name": v.get("name", k),
                    "type": v.get("type", "other"),
                    "price": v.get("price", 0),
                    "currency": v.get("currency", "coins"),
                }
                for k, v in cfg.items.items()
            ],
            "config_labels": CONFIG_LABELS,
        }

    async def overview(self, _query: dict, _body: dict) -> dict:
        total_players = await self.p.db.async_get_total_players()
        total_monsters = await self.p.db.async_get_total_monsters()
        total_battles = await self.p.db.async_get_total_battles()
        economy = await self.p.db.async_get_total_economy()
        active_players = await self.p.db.async_get_active_state_players()
        top_wins = await self.p.db.async_get_leaderboard("wins", 5)
        top_level = await self.p.db.async_get_leaderboard("level", 5)

        tower_count = sum(1 for x in active_players if (x.get("game_state_data") or {}).get("tower_floor"))
        cfg = self.p.game_config

        return {
            "metrics": {
                "player_count": total_players,
                "battling_count": len(active_players),
                "tower_count": tower_count,
                "monster_count": total_monsters,
                "battle_count": total_battles,
                "total_coins": economy.get("total_coins", 0),
                "total_diamonds": economy.get("total_diamonds", 0),
                "total_wins": economy.get("total_wins", 0),
                "total_losses": economy.get("total_losses", 0),
            },
            "config_counts": {
                "monsters": len(cfg.monsters),
                "skills": len(cfg.skills),
                "bosses": len(cfg.bosses),
                "items": len(cfg.items),
                "shop_items": sum(1 for v in cfg.items.values() if v.get("shop_available")),
                "natures": len(cfg.natures),
                "types": len(cfg.types),
                "weathers": len(cfg.weathers),
            },
            "active_sessions": active_players[:10],
            "top_wins": top_wins,
            "top_level": top_level,
        }

    # ==================== Players ====================

    async def players_list(self, query: dict, _body: dict) -> dict:
        page = _int(query.get("page"), "页码", default=1, minimum=1)
        page_size = _int(query.get("page_size"), "每页条数", default=15, minimum=1, maximum=100)
        search = _text(query.get("search"))
        sort_by = _text(query.get("sort_by")) or "level"
        state_filter = _text(query.get("state"))

        rows, total = await self.p.db.async_list_players_paginated(
            page=page,
            page_size=page_size,
            search=search,
            sort_by=sort_by,
            state_filter=state_filter,
        )
        return {"items": rows, "total": total, "page": page, "page_size": page_size}

    async def player_detail(self, query: dict, _body: dict) -> dict:
        uid = _text(query.get("user_id"), "用户 ID", required=True)
        player = await self.p.player_manager.get_player(uid, auto_recover_stamina=False)
        if not player:
            raise ApiError(f"玩家 {uid} 不存在", 404)
        monsters = await self.p.player_manager.get_monsters(uid)
        inventory = await self.p.player_manager.get_inventory(uid)
        boss_records = await self.p.db.async_get_player_boss_records(uid)
        buffs = await self.p.player_manager.get_active_buffs(uid)
        return {
            "player": player,
            "monster_count": len(monsters),
            "item_count": sum(inventory.values()),
            "boss_clear_count": len(boss_records),
            "buffs": buffs,
        }

    async def player_create(self, _query: dict, body: dict) -> dict:
        uid = _text(body.get("user_id"), "用户 ID", required=True, max_len=64)
        if await self.p.db.async_player_exists(uid):
            raise ApiError(f"用户 ID「{uid}」已存在")
        name = _text(body.get("name"), "玩家昵称", required=True, max_len=32)
        coins = _int(body.get("coins"), "初始金币", default=1000, minimum=0)
        diamonds = _int(body.get("diamonds"), "初始钻石", default=0, minimum=0)
        level = _int(body.get("level"), "初始等级", default=1, minimum=1, maximum=100)
        stamina = _int(body.get("stamina"), "初始体力", default=self.p.max_stamina, minimum=0, maximum=9999)
        starter_id = _text(body.get("starter_monster_id"))
        template = self.p.game_config.get_item("monsters", starter_id) if starter_id else None
        if starter_id and not template:
            raise ApiError(f"精灵模板「{starter_id}」不存在")

        await self.p.player_manager.create_player(uid, name)
        await self.p.player_manager.update_player(
            uid,
            {
                "coins": coins,
                "diamonds": diamonds,
                "level": level,
                "stamina": stamina,
                "max_stamina": max(self.p.max_stamina, stamina),
            },
        )

        if template:
            monster = MonsterInstance.from_template(
                template=template,
                level=5,
                config_manager=self.p.game_config,
                trainer_id=uid,
                trainer_name=name,
                caught_at="admin",
            )
            await self.p.player_manager.add_monster(uid, monster)
            await self.p.player_manager.set_team(uid, [monster.instance_id])

        return {"message": f"已创建玩家「{name}」({uid})"}

    async def player_update(self, _query: dict, body: dict) -> dict:
        uid = _text(body.get("user_id"), "用户 ID", required=True)
        player = await self.p.db.async_get_player(uid)
        if not player:
            raise ApiError(f"玩家 {uid} 不存在", 404)

        updates: Dict[str, Any] = {
            "name": _text(body.get("name"), "昵称", required=True, max_len=32),
            "level": _int(body.get("level"), "等级", default=player["level"], minimum=1, maximum=100),
            "exp": _int(body.get("exp"), "经验", default=player["exp"], minimum=0),
            "coins": _int(body.get("coins"), "金币", default=player["coins"], minimum=0),
            "diamonds": _int(body.get("diamonds"), "钻石", default=player["diamonds"], minimum=0),
            "stamina": _int(body.get("stamina"), "当前体力", default=player["stamina"], minimum=0, maximum=9999),
            "max_stamina": _int(body.get("max_stamina"), "体力上限", default=player["max_stamina"], minimum=10, maximum=9999),
            "wins": _int(body.get("wins"), "胜场", default=player["wins"], minimum=0),
            "losses": _int(body.get("losses"), "败场", default=player["losses"], minimum=0),
            "tower_floor": _int(
                body.get("tower_floor"), "爬塔层数", default=player["tower_floor"], minimum=0, maximum=100000
            ),
        }

        # 调低体力后从现在开始恢复，否则满体力期间的时间会立刻把它补回来
        if updates["stamina"] < player["stamina"]:
            updates["last_stamina_update"] = _now()
        await self.p.player_manager.update_player(uid, updates)

        if _bool(body.get("reset_state")):
            await self._force_reset_player_state(uid)

        return {"message": f"已更新玩家「{updates['name']}」的数据"}

    async def player_adjust(self, _query: dict, body: dict) -> dict:
        uid = _text(body.get("user_id"), "用户 ID", required=True)
        player = await self.p.db.async_get_player(uid)
        if not player:
            raise ApiError(f"玩家 {uid} 不存在", 404)

        coins_delta = _int(body.get("coins_delta"), "金币变动", default=0)
        diamonds_delta = _int(body.get("diamonds_delta"), "钻石变动", default=0)
        exp_delta = _int(body.get("exp_delta"), "经验变动", default=0)
        stamina_delta = _int(body.get("stamina_delta"), "体力变动", default=0)

        if coins_delta == 0 and diamonds_delta == 0 and exp_delta == 0 and stamina_delta == 0:
            raise ApiError("请至少填写一项非零的调整数值")

        new_coins = max(0, int(player["coins"]) + coins_delta)
        new_diamonds = max(0, int(player["diamonds"]) + diamonds_delta)
        new_stamina = max(0, min(int(player["max_stamina"]), int(player["stamina"]) + stamina_delta))
        updates = {"coins": new_coins, "diamonds": new_diamonds}
        if stamina_delta:
            updates["stamina"] = new_stamina
        if stamina_delta < 0:
            updates["last_stamina_update"] = _now()
        await self.p.player_manager.update_player(uid, updates)

        if exp_delta > 0:
            await self.p.player_manager.add_exp(uid, exp_delta)
        elif exp_delta < 0:
            new_exp = max(0, int(player["exp"]) + exp_delta)
            await self.p.player_manager.update_player(uid, {"exp": new_exp})

        return {"message": f"已调整「{player['name']}」的资源"}

    async def _force_reset_player_state(self, uid: str) -> None:
        self.p.battle_handlers.clear_player_battles(uid)
        await self.p.db.async_clear_game_state(uid)

    async def player_reset_state(self, _query: dict, body: dict) -> dict:
        uid = _text(body.get("user_id"), "用户 ID", required=True)
        player = await self.p.db.async_get_player(uid)
        if not player:
            raise ApiError(f"玩家 {uid} 不存在", 404)
        await self._force_reset_player_state(uid)
        return {"message": f"已重置「{player['name']}」的战斗状态为空闲"}

    async def player_delete(self, _query: dict, body: dict) -> dict:
        uid = _text(body.get("user_id"), "用户 ID", required=True)
        player = await self.p.db.async_get_player(uid)
        if not player:
            raise ApiError(f"玩家 {uid} 不存在", 404)
        await self._force_reset_player_state(uid)
        await self.p.db.async_delete_player_cascade(uid)
        return {"message": f"已彻底删除玩家「{player['name']}」及其所有精灵与资产"}

    # ==================== Player Assets Subview ====================

    async def player_assets(self, query: dict, _body: dict) -> dict:
        uid = _text(query.get("user_id"), "用户 ID", required=True)
        player = await self.p.player_manager.get_player(uid, auto_recover_stamina=False)
        if not player:
            raise ApiError(f"玩家 {uid} 不存在", 404)

        monsters = await self.p.player_manager.get_monsters(uid)
        inventory = await self.p.player_manager.get_inventory(uid)
        boss_records = await self.p.db.async_get_player_boss_records(uid)
        items_cfg = self.p.game_config.items
        natures_cfg = self.p.game_config.natures

        monster_rows = []
        for m in monsters:
            nature_id = m.get("nature_id", "hardy")
            nature_name = natures_cfg.get(nature_id, {}).get("name", nature_id)
            monster_rows.append(
                {
                    "instance_id": m.get("instance_id", ""),
                    "template_id": m.get("template_id") or m.get("name", ""),
                    "name": m.get("name", ""),
                    "nickname": m.get("nickname", ""),
                    "level": m.get("level", 1),
                    "exp": m.get("exp", 0),
                    "rarity": m.get("rarity", 1),
                    "types": m.get("types", []),
                    "nature": nature_id,
                    "nature_name": nature_name,
                    "current_hp": m.get("current_hp", 0),
                    "max_hp": m.get("max_hp") or m.get("stats", {}).get("hp", 1),
                    "status": m.get("status") or "",
                    "skills": m.get("skills", []),
                    "is_in_team": bool(m.get("_is_in_team")),
                    "team_position": m.get("_team_position", -1),
                }
            )

        item_rows = []
        for item_id, amount in sorted(inventory.items(), key=lambda kv: kv[0]):
            if amount <= 0:
                continue
            icfg = items_cfg.get(item_id, {})
            item_rows.append(
                {
                    "item_id": item_id,
                    "name": icfg.get("name", item_id),
                    "type": icfg.get("type", "other"),
                    "rarity": icfg.get("rarity", 1),
                    "amount": amount,
                }
            )

        return {
            "player": player,
            "monsters": monster_rows,
            "items": item_rows,
            "boss_records": boss_records,
            "max_team_size": self.p.player_manager.MAX_TEAM_SIZE,
            "max_monster_capacity": self.p.player_manager.MAX_MONSTER_CAPACITY,
        }

    async def player_monster_give(self, _query: dict, body: dict) -> dict:
        uid = _text(body.get("user_id"), "用户 ID", required=True)
        player = await self.p.db.async_get_player(uid)
        if not player:
            raise ApiError(f"玩家 {uid} 不存在", 404)

        template_id = _text(body.get("template_id"), "精灵模板", required=True)
        template = self.p.game_config.get_item("monsters", template_id)
        if not template:
            raise ApiError(f"精灵模板「{template_id}」不存在")

        level = _int(body.get("level"), "等级", default=5, minimum=1, maximum=100)
        nature_id = _text(body.get("nature")) or None
        if nature_id and nature_id not in self.p.game_config.natures:
            raise ApiError(f"性格「{nature_id}」不存在")
        nickname = _text(body.get("nickname"), "昵称", max_len=12)

        monster = MonsterInstance.from_template(
            template=template,
            level=level,
            config_manager=self.p.game_config,
            nature_id=nature_id,
            trainer_id=uid,
            trainer_name=player["name"],
            caught_at="admin",
        )
        if nickname:
            monster.set_nickname(nickname)

        ok = await self.p.player_manager.add_monster(uid, monster)
        if not ok:
            raise ApiError("该玩家的精灵背包已满")

        if _bool(body.get("add_to_team")):
            await self.p.player_manager.add_to_team(uid, monster.instance_id)

        return {"message": f"已向「{player['name']}」发放 Lv.{level} {monster.get_display_name()}"}

    async def player_monster_update(self, _query: dict, body: dict) -> dict:
        uid = _text(body.get("user_id"), "用户 ID", required=True)
        instance_id = _text(body.get("instance_id"), "精灵实例 ID", required=True)
        m_data = next(
            (m for m in await self.p.player_manager.get_monsters(uid) if m.get("instance_id") == instance_id), None
        )
        if not m_data:
            raise ApiError("精灵实例不存在", 404)
        self._require_idle(uid)

        monster = MonsterInstance.from_dict(m_data, self.p.game_config)
        nickname = _text(body.get("nickname"), "昵称", max_len=12)
        monster.nickname = nickname

        new_level = _int(body.get("level"), "等级", default=monster.level, minimum=1, maximum=100)
        old_hp = monster.current_hp
        if new_level != monster.level:
            monster.level, monster.exp = new_level, 0
            monster.recalculate_stats(self.p.game_config)

        if _bool(body.get("full_heal")):
            monster.current_hp = monster.max_hp
            monster.status = None
            monster.status_turns = 0
        elif not _blank(body.get("current_hp")):
            # 血量没有改动时沿用按等级换算后的值；超过上限按上限计算
            hp = _int(body.get("current_hp"), "当前HP", minimum=0)
            if hp != old_hp:
                monster.current_hp = min(hp, monster.max_hp)

        if _bool(body.get("clear_status")):
            monster.status = None
            monster.status_turns = 0

        await self.p.player_manager.update_monster(monster)

        team_action = _text(body.get("team_action"))
        if team_action == "deploy":
            if not await self.p.player_manager.add_to_team(uid, instance_id):
                raise ApiError(f"上阵失败：队伍已满（上限 {self.p.player_manager.MAX_TEAM_SIZE} 只）或已在队中")
        elif team_action == "withdraw":
            team = await self.p.player_manager.get_team(uid)
            if len(team) <= 1 and any(x.get("instance_id") == instance_id for x in team):
                raise ApiError("队伍至少需要保留 1 只精灵")
            await self.p.player_manager.remove_from_team(uid, instance_id)

        return {"message": f"已更新精灵「{monster.get_display_name()}」"}

    async def player_monsters_heal(self, _query: dict, body: dict) -> dict:
        uid = _text(body.get("user_id"), "用户 ID", required=True)
        player = await self.p.db.async_get_player(uid)
        if not player:
            raise ApiError(f"玩家 {uid} 不存在", 404)
        self._require_idle(uid)
        healed = await self.p.player_manager.heal_all_monsters(uid)
        return {"message": f"已为「{player['name']}」治疗 {healed} 只精灵"}

    async def player_monster_delete(self, _query: dict, body: dict) -> dict:
        uid = _text(body.get("user_id"), "用户 ID", required=True)
        instance_id = _text(body.get("instance_id"), "精灵实例 ID", required=True)
        monsters = await self.p.player_manager.get_monsters(uid)
        target = next((m for m in monsters if m.get("instance_id") == instance_id), None)
        if not target:
            raise ApiError("未找到该精灵实例", 404)
        self._require_idle(uid)
        await self.p.db.async_delete_monster(instance_id)
        if target.get("_is_in_team"):
            remaining = [m["instance_id"] for m in await self.p.player_manager.get_team(uid)]
            await self.p.db.async_set_team(uid, remaining, max_team_size=max(1, len(remaining)))
        if target.get("held_item"):
            await self.p.player_manager.add_item(uid, target["held_item"], 1)
        name = target.get("nickname") or target.get("name", instance_id)
        return {"message": f"已移除精灵「{name}」"}

    async def player_item_set(self, _query: dict, body: dict) -> dict:
        uid = _text(body.get("user_id"), "用户 ID", required=True)
        if not await self.p.db.async_player_exists(uid):
            raise ApiError(f"玩家 {uid} 不存在", 404)
        item_id = _text(body.get("item_id"), "道具", required=True)
        if item_id not in self.p.game_config.items:
            raise ApiError(f"道具「{item_id}」不在图鉴配置中")

        mode = _text(body.get("mode")) or "add"
        item_name = self.p.game_config.items[item_id].get("name", item_id)
        if mode == "set":
            amount = _int(body.get("amount"), "数量", minimum=0, maximum=999999)
            final = await self.p.db.async_set_item_amount(uid, item_id, amount)
            return {"message": f"已将「{item_name}」数量设为 {final}"}
        elif mode == "remove":
            amount = _int(body.get("amount"), "扣除数量", default=1, minimum=1, maximum=999999)
            cur = await self.p.db.async_get_item_count(uid, item_id)
            final = await self.p.db.async_set_item_amount(uid, item_id, max(0, cur - amount))
            return {"message": f"已扣除「{item_name}」×{amount}，剩余 {final}"}
        else:
            amount = _int(body.get("amount"), "发放数量", default=1, minimum=1, maximum=999999)
            final = await self.p.db.async_add_item(uid, item_id, amount)
            return {"message": f"已发放「{item_name}」×{amount}，当前持有 {final}"}

    async def player_boss_record_delete(self, _query: dict, body: dict) -> dict:
        uid = _text(body.get("user_id"), "用户 ID", required=True)
        boss_id = _text(body.get("boss_id"), "首领 ID", required=True)
        ok = await self.p.db.async_delete_boss_record(uid, boss_id)
        if not ok:
            raise ApiError("未找到对应的首领通关记录", 404)
        return {"message": f"已清除首领「{boss_id}」的通关记录"}

    # ==================== Game Config CRUD ====================

    async def config_list(self, query: dict, _body: dict) -> dict:
        kind = _text(query.get("kind"), "配置分类", required=True)
        if kind not in CONFIG_LABELS:
            raise ApiError(f"未知配置分类：{kind}")

        if kind == "catch_config":
            return {"kind": kind, "data": self.p.game_config.catch_config}

        raw = self.p.game_config.get(kind)
        search = _text(query.get("search")).lower()
        type_filter = _text(query.get("type_filter"))
        shop_only = _bool(query.get("shop_only"))

        items = []
        for item_id, val in raw.items():
            row = dict(val) if isinstance(val, dict) else {"value": val}
            row.setdefault("id", item_id)
            if kind == "bosses":
                row["_floor"] = tower.boss_floor(self.p.game_config, item_id)

            if search:
                hay = f"{item_id} {row.get('name', '')} {row.get('description', '')}".lower()
                if search not in hay:
                    continue
            if type_filter:
                if kind in ("monsters", "bosses"):
                    if type_filter not in (row.get("types") or []):
                        continue
                elif kind in ("skills", "items"):
                    if row.get("type") != type_filter:
                        continue
            if kind == "items" and shop_only and not row.get("shop_available"):
                continue
            items.append(row)

        if kind == "bosses":
            items.sort(key=lambda x: x["_floor"])
        return {"kind": kind, "items": items, "total": len(items)}

    def _build_config_entry(self, kind: str, item_id: str, data: dict) -> dict:
        if kind == "monsters":
            base_stats = _parse_json_field(data.get("base_stats"), "基础属性", dict, {})
            clean_stats = {
                k: _int(base_stats.get(k, data.get(f"stat_{k}", 50)), f"属性 {k}", minimum=1, maximum=999)
                for k in STAT_KEYS
            }
            evo_to = _text(data.get("evolution_to"))
            evo_lv = _int(data.get("evolution_level"), "进化等级", default=0, minimum=0, maximum=100)
            evolution = {"to": evo_to, "level": max(1, evo_lv)} if evo_to else None
            learnable = _parse_json_field(data.get("learnable_skills"), "升级学习技能", dict, {})
            if not all(str(lv).isdecimal() and isinstance(s, str) and s for lv, s in learnable.items()):
                raise ApiError('升级学习技能应为 {"等级": "技能 ID"}，如 {"15": "flame"}')
            wild = {
                key: _int(data.get(key), label, minimum=low, maximum=high)
                for key, label, low, high in (("wild_level", "野外出现等级", 1, 100), ("wild_weight", "野外出现权重", 0, 1000))
                if not _blank(data.get(key))
            }
            return {
                **wild,
                "id": item_id,
                "name": _text(data.get("name"), "名称", required=True, max_len=40),
                "description": _text(data.get("description"), "描述", max_len=400),
                "types": _str_list(data.get("types")) or ["normal"],
                "rarity": _int(data.get("rarity"), "稀有度", default=3, minimum=1, maximum=5),
                "base_stats": clean_stats,
                "skills": _str_list(data.get("skills")),
                "learnable_skills": learnable,
                "evolution": evolution,
            }

        if kind == "skills":
            effects = _dict_list(data.get("effects"), "技能效果", "type")
            entry = {
                "id": item_id,
                "name": _text(data.get("name"), "名称", required=True, max_len=40),
                "description": _text(data.get("description"), "描述", max_len=400),
                "type": _text(data.get("type"), "属性", required=True, max_len=32),
                "category": _text(data.get("category")) or "physical",
                "power": _int(data.get("power"), "威力", default=0, minimum=0, maximum=500),
                "accuracy": _int(data.get("accuracy"), "命中率", default=100, minimum=1, maximum=100),
                "priority": _int(data.get("priority"), "先制优先级", default=0, minimum=-5, maximum=5),
                "effects": effects,
            }
            return entry

        if kind == "bosses":
            base_stats = _parse_json_field(data.get("base_stats"), "基础属性", dict, {})
            clean_stats = {
                k: _int(base_stats.get(k, data.get(f"stat_{k}", 100)), f"属性 {k}", minimum=1, maximum=9999)
                for k in STAT_KEYS
            }
            drops = _dict_list(data.get("drops"), "掉落列表", "item_id")
            return {
                "id": item_id,
                "name": _text(data.get("name"), "首领名称", required=True, max_len=40),
                "description": _text(data.get("description"), "描述", max_len=400),
                "types": _str_list(data.get("types")) or ["normal"],
                "level": _int(data.get("level"), "等级", default=20, minimum=1, maximum=100),
                "base_stats": clean_stats,
                "skills": _str_list(data.get("skills")),
                "rewards": {
                    "exp": _int(data.get("reward_exp"), "经验奖励", default=500, minimum=0),
                    "coins": _int(data.get("reward_coins"), "金币奖励", default=300, minimum=0),
                    "diamonds": _int(data.get("reward_diamonds"), "钻石奖励", default=5, minimum=0),
                    "drops": drops,
                },
            }

        if kind == "items":
            effect = _parse_json_field(data.get("effect"), "效果参数", dict, {})
            return {
                "id": item_id,
                "name": _text(data.get("name"), "物品名称", required=True, max_len=40),
                "description": _text(data.get("description"), "描述", max_len=400),
                "type": _text(data.get("type")) or "tool",
                "category": _text(data.get("category")) or "other",
                "rarity": _int(data.get("rarity"), "稀有度", default=1, minimum=1, maximum=5),
                "price": _int(data.get("price"), "售价", default=0, minimum=0),
                "currency": "diamonds" if _text(data.get("currency")) == "diamonds" else "coins",
                "shop_available": _bool(data.get("shop_available")),
                "sellable": _bool(data.get("sellable")),
                "sell_price": _int(data.get("sell_price"), "回收价", default=0, minimum=0),
                "max_stack": _int(data.get("max_stack"), "堆叠上限", default=99, minimum=1, maximum=9999),
                "effect": effect,
            }

        if kind == "natures":
            buff_stat = _text(data.get("buff_stat")) or None
            debuff_stat = _text(data.get("debuff_stat")) or None
            return {
                "id": item_id,
                "name": _text(data.get("name"), "性格名称", required=True, max_len=32),
                "buff_stat": buff_stat,
                "buff_percent": _int(data.get("buff_percent"), "增益幅度(%)", default=0, minimum=0, maximum=100),
                "debuff_stat": debuff_stat,
                "debuff_percent": _int(data.get("debuff_percent"), "减益幅度(%)", default=0, minimum=0, maximum=100),
                "weight": _int(data.get("weight"), "随机权重", default=10, minimum=1, maximum=1000),
                "description": _text(data.get("description"), "描述", max_len=200),
            }

        if kind == "types":
            return {
                "id": item_id,
                "name": _text(data.get("name"), "属性名称", required=True, max_len=20),
                "icon": _text(data.get("icon"), "图标", max_len=16) or "✨",
                "color": _text(data.get("color"), "主题色", max_len=20) or "#3C96CA",
                "strong_against": _str_list(data.get("strong_against")),
                "weak_against": _str_list(data.get("weak_against")),
                "description": _text(data.get("description"), "描述", max_len=200),
            }

        if kind == "weathers":
            effects = _parse_json_field(data.get("effects"), "天气效果", dict, {})
            return {
                "id": item_id,
                "name": _text(data.get("name"), "天气名称", required=True, max_len=32),
                "icon": _text(data.get("icon"), "图标", max_len=16) or "☀️",
                "description": _text(data.get("description"), "描述", max_len=300),
                "effects": effects,
                "dot_damage": _int(data.get("dot_damage"), "每回合扣血(%)", default=0, minimum=0, maximum=50),
                "dot_immune_types": _str_list(data.get("dot_immune_types")),
                "prevent_status": _str_list(data.get("prevent_status")),
            }

        raise ApiError(f"不支持编辑配置分类：{kind}")

    async def config_save(self, _query: dict, body: dict) -> dict:
        kind = _text(body.get("kind"), "配置分类", required=True)
        if kind not in CONFIG_LABELS or kind == "catch_config":
            raise ApiError(f"无效配置分类：{kind}")
        is_new = _bool(body.get("is_new"))
        item_id = _text(body.get("id"), "条目 ID", required=True, max_len=64)
        payload = body.get("data") if isinstance(body.get("data"), dict) else body

        existing = self.p.game_config.get(kind)
        if is_new and item_id in existing:
            raise ApiError(f"ID「{item_id}」已存在，请换一个或直接编辑原条目")
        if not is_new and item_id not in existing:
            raise ApiError(f"条目「{item_id}」不存在", 404)

        if kind == "items" and len(f"{item_id} {_text(payload.get('name'))}".split()) > 2:
            raise ApiError("物品 ID 和名称不能包含空格，否则玩家无法用指令使用它")

        # 表单没有覆盖的字段（如获取方式）保留原值；清空的野外设置恢复为自动
        kept = {
            k: v for k, v in existing.get(item_id, {}).items()
            if not (k in ("wild_level", "wild_weight") and k in payload)
        }
        entry = {**kept, **self._build_config_entry(kind, item_id, payload)}
        ok = await self.p.game_config.set_item_async(kind, item_id, entry)
        if not ok:
            raise ApiError("保存配置失败，请检查数据目录权限或 JSON 文件完整性", 500)
        return {"message": f"已保存{CONFIG_LABELS[kind]}「{entry.get('name', item_id)}」并热生效"}

    async def config_delete(self, _query: dict, body: dict) -> dict:
        kind = _text(body.get("kind"), "配置分类", required=True)
        if kind not in CONFIG_LABELS or kind == "catch_config":
            raise ApiError(f"无效配置分类：{kind}")
        item_id = _text(body.get("id"), "条目 ID", required=True)
        existing = self.p.game_config.get(kind)
        if item_id not in existing:
            raise ApiError(f"条目「{item_id}」不存在", 404)
        if kind in ("natures", "types", "weathers") and len(existing) <= 1:
            raise ApiError(f"{CONFIG_LABELS[kind]}至少需要保留 1 项")

        ok = await self.p.game_config.delete_item_async(kind, item_id)
        if not ok:
            raise ApiError("删除配置失败", 500)
        return {"message": f"已删除{CONFIG_LABELS[kind]}「{item_id}」"}

    async def config_catch_save(self, _query: dict, body: dict) -> dict:
        rarity_rates = {}
        for star in ("1", "2", "3", "4", "5"):
            rarity_rates[star] = _float(
                body.get(f"rarity_{star}"), f"{star}星捕捉率", default=0.5, minimum=0.01, maximum=1.0
            )
        hp_min = _float(body.get("hp_min"), "满血捕捉修正", default=0.0, minimum=0.0, maximum=2.0)
        hp_max = _float(body.get("hp_max"), "残血捕捉修正", default=1.0, minimum=hp_min, maximum=5.0)
        min_rate = _float(body.get("min_catch_rate"), "最低捕捉率", default=0.01, minimum=0.0, maximum=1.0)
        max_rate = _float(body.get("max_catch_rate"), "最高捕捉率", default=0.95, minimum=min_rate, maximum=1.0)
        ball_mults = _parse_json_field(body.get("ball_multipliers"), "精灵球倍率", dict, {})

        new_cfg = {
            "rarity_catch_rates": rarity_rates,
            "hp_modifier": {
                "min_multiplier": hp_min,
                "max_multiplier": hp_max,
                "description": _text(body.get("hp_description"))
                or "满血时倍率为下限，血量越低越接近上限",
            },
            "ball_multipliers": {str(k): _float(v, f"{k} 倍率", minimum=0) for k, v in ball_mults.items()},
            "min_catch_rate": min_rate,
            "max_catch_rate": max_rate,
        }
        ok = await self.p.game_config.set_async("catch_config", new_cfg)
        if not ok:
            raise ApiError("保存捕捉参数失败", 500)
        return {"message": "捕捉系统参数已保存并热生效"}

    # ==================== Rankings ====================

    async def rankings(self, query: dict, _body: dict) -> dict:
        kind = _text(query.get("kind")) or "wins"
        limit = _int(query.get("limit"), "条数", default=30, minimum=1, maximum=100)
        valid = {"wins", "level", "coins", "diamonds", "monsters", "tower", "pvp"}
        if kind not in valid:
            kind = "wins"
        rows = await self.p.db.async_get_leaderboard(kind, limit)
        return {"kind": kind, "items": rows}

    # ==================== Broadcast & Operations ====================

    async def broadcast_currency(self, _query: dict, body: dict) -> dict:
        coins = _int(body.get("coins"), "金币", default=0)
        diamonds = _int(body.get("diamonds"), "钻石", default=0)
        exp = _int(body.get("exp"), "经验", default=0)
        stamina = _int(body.get("stamina"), "体力", default=0)
        if coins == 0 and diamonds == 0 and exp == 0 and stamina == 0:
            raise ApiError("请至少填写一项非零的全服发放或扣除数值")
        affected = await self.p.db.async_broadcast_currency(
            coins=coins, diamonds=diamonds, exp=exp, stamina=stamina
        )
        return {"message": f"已对全服 {affected} 位玩家应用资源变动", "affected": affected}

    async def broadcast_item(self, _query: dict, body: dict) -> dict:
        item_id = _text(body.get("item_id"), "道具", required=True)
        if item_id not in self.p.game_config.items:
            raise ApiError(f"道具「{item_id}」不存在")
        amount = _int(body.get("amount"), "数量", default=1, minimum=1, maximum=99999)
        affected = await self.p.db.async_broadcast_item(item_id, amount)
        item_name = self.p.game_config.items[item_id].get("name", item_id)
        return {"message": f"已向全服 {affected} 位玩家发放「{item_name}」×{amount}", "affected": affected}

    async def ops_heal_all(self, _query: dict, _body: dict) -> dict:
        healed = await self.p.db.async_heal_all_monsters_global()
        return {"message": f"全服精灵治疗完成，共恢复 {healed} 只精灵", "healed": healed}

    async def ops_clear_states(self, _query: dict, _body: dict) -> dict:
        battles = self.p.battle_handlers.clear_all_battles()
        db_cleared = await self.p.db.async_clear_all_game_states()
        return {
            "message": f"已清理 {db_cleared} 条活跃状态（进行中的战斗 {battles} 场）",
            "cleared": db_cleared,
        }

    async def ops_reload(self, _query: dict, _body: dict) -> dict:
        await self.p.game_config.reload_all()
        self.p._load_settings()
        return {"message": "已热重载全部 JSON 配置文件与插件设置"}

    async def ops_sync_defaults(self, _query: dict, _body: dict) -> dict:
        added = await self.p.game_config.sync_defaults_async()
        total_added = sum(added.values())
        return {
            "message": f"已同步出厂默认配置，共补齐 {total_added} 条新增设定（保留已有自定义项）",
            "added": added,
        }

    async def ops_reset_config(self, _query: dict, body: dict) -> dict:
        kind = _text(body.get("kind"), "配置分类", required=True)
        if kind not in CONFIG_LABELS:
            raise ApiError(f"未知配置分类：{kind}")
        ok = await self.p.game_config.reset_config_async(kind)
        if not ok:
            raise ApiError(f"重置「{CONFIG_LABELS[kind]}」失败", 500)
        return {"message": f"已将「{CONFIG_LABELS[kind]}」恢复为出厂默认配置"}
