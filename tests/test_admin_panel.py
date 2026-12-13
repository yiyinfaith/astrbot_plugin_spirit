"""精灵世界内嵌 WebUI 管理接口全链路与前后端交互绑定静态核对测试。"""

from __future__ import annotations

import asyncio
import re
from pathlib import Path

import pytest

from astrbot_stub import load_plugin

PLUGIN_ROOT = Path(__file__).resolve().parent.parent


def test_admin_api_full_lifecycle(tmp_path):
    plugin, _ = load_plugin(tmp_path)
    api = plugin.admin_api

    async def scenario():
        # 1. Meta & Overview
        meta = await api.call(api.meta)
        assert meta["plugin_id"] == "astrbot_plugin_spirit"
        assert len(meta["monsters"]) > 0
        assert len(meta["items"]) > 0

        # 2. 创建训练师（带初始精灵）
        r = await api.call(
            api.player_create,
            body={
                "user_id": "10001",
                "name": "小智",
                "coins": 2000,
                "diamonds": 50,
                "level": 8,
                "starter_monster_id": "烈焰龙",
            },
        )
        assert "小智" in r["message"]

        # 3. 列表查询、详情、编辑、调资源
        plist = await api.call(api.players_list, query={"search": "小智", "sort_by": "level"})
        assert plist["total"] == 1
        assert plist["items"][0]["monster_count"] == 1

        detail = await api.call(api.player_detail, query={"user_id": "10001"})
        assert detail["player"]["coins"] == 2000

        await api.call(
            api.player_adjust,
            body={"user_id": "10001", "coins_delta": 500, "diamonds_delta": 10, "exp_delta": 100},
        )
        detail2 = await api.call(api.player_detail, query={"user_id": "10001"})
        assert detail2["player"]["coins"] == 2500
        assert detail2["player"]["diamonds"] == 60

        await api.call(
            api.player_update,
            body={"user_id": "10001", "name": "真新镇小智", "level": 12, "wins": 5, "tower_floor": 7},
        )
        assert (await api.call(api.player_detail, query={"user_id": "10001"}))["player"]["tower_floor"] == 7

        # 4. 二级资产页：发放精灵、编辑精灵、一键治疗、道具管理、首领记录
        await api.call(
            api.player_monster_give,
            body={
                "user_id": "10001",
                "template_id": "水灵精",
                "level": 15,
                "nickname": "小水",
                "add_to_team": True,
            },
        )
        assets = await api.call(api.player_assets, query={"user_id": "10001"})
        assert len(assets["monsters"]) == 2
        water_inst = next(m for m in assets["monsters"] if m["nickname"] == "小水")
        assert water_inst["is_in_team"] is True

        await api.call(
            api.player_monster_update,
            body={
                "user_id": "10001",
                "instance_id": water_inst["instance_id"],
                "nickname": "大水",
                "level": 18,
                "current_hp": 10,
                "team_action": "withdraw",
            },
        )
        await api.call(api.player_monsters_heal, body={"user_id": "10001"})
        assets2 = await api.call(api.player_assets, query={"user_id": "10001"})
        healed_water = next(m for m in assets2["monsters"] if m["instance_id"] == water_inst["instance_id"])
        assert healed_water["current_hp"] == healed_water["max_hp"]
        assert healed_water["is_in_team"] is False

        await api.call(
            api.player_item_set,
            body={"user_id": "10001", "item_id": "精灵球", "mode": "add", "amount": 10},
        )
        await api.call(
            api.player_item_set,
            body={"user_id": "10001", "item_id": "精灵球", "mode": "set", "amount": 7},
        )
        await plugin.db.async_record_boss_clear("10001", "森林守护者")
        assets3 = await api.call(api.player_assets, query={"user_id": "10001"})
        assert assets3["items"][0]["amount"] == 7
        assert len(assets3["boss_records"]) == 1

        await api.call(api.player_boss_record_delete, body={"user_id": "10001", "boss_id": "森林守护者"})
        await api.call(
            api.player_monster_delete,
            body={"user_id": "10001", "instance_id": water_inst["instance_id"]},
        )

        # 5. 游戏配置全 CRUD（精灵、技能、首领、道具、性格、属性、天气、捕捉参数）
        await api.call(
            api.config_save,
            body={
                "kind": "monsters",
                "is_new": True,
                "id": "测试星灵",
                "data": {
                    "name": "测试星灵",
                    "types": "light,fire",
                    "rarity": 5,
                    "stat_hp": 90,
                    "stat_attack": 85,
                    "stat_defense": 80,
                    "stat_sp_attack": 110,
                    "stat_sp_defense": 95,
                    "stat_speed": 100,
                    "skills": "火球术, 撞击",
                    "wild_level": "",
                    "wild_weight": "0",
                    "description": "单元测试创建的精灵",
                },
            },
        )
        mlist = await api.call(api.config_list, query={"kind": "monsters", "search": "测试星灵"})
        assert mlist["total"] == 1
        assert "wild_level" not in mlist["items"][0] and mlist["items"][0]["wild_weight"] == 0
        blist = await api.call(api.config_list, query={"kind": "bosses"})
        assert [b["_floor"] for b in blist["items"]] == list(range(10, 111, 10))
        await api.call(api.config_delete, body={"kind": "monsters", "id": "测试星灵"})

        await api.call(
            api.config_catch_save,
            body={
                "rarity_1": 0.9,
                "rarity_2": 0.7,
                "rarity_3": 0.5,
                "rarity_4": 0.3,
                "rarity_5": 0.2,
                "hp_min": 0.1,
                "hp_max": 1.0,
                "min_catch_rate": 0.05,
                "max_catch_rate": 0.95,
                "ball_multipliers": '{"精灵球": 1.0, "大师球": 3.5}',
            },
        )
        catch_res = await api.call(api.config_list, query={"kind": "catch_config"})
        assert catch_res["data"]["rarity_catch_rates"]["5"] == 0.2

        # 6. 排行榜与全服运维
        ranks = await api.call(api.rankings, query={"kind": "wins"})
        assert ranks["items"][0]["name"] == "真新镇小智"

        await api.call(api.broadcast_currency, body={"coins": 100, "diamonds": 5})
        await api.call(api.broadcast_item, body={"item_id": "治疗药水", "amount": 3})
        await api.call(api.ops_heal_all)
        await api.call(api.ops_clear_states)
        await api.call(api.ops_reload)
        await api.call(api.ops_sync_defaults)
        await api.call(api.ops_reset_config, body={"kind": "catch_config"})

        # 7. 总览检查
        ov = await api.call(api.overview)
        assert ov["metrics"]["player_count"] == 1

        # 8. 级联删除（包含精灵 + 道具 + 首领记录，确认不会触发 SQLite 外键错误）
        await plugin.db.async_record_boss_clear("10001", "森林守护者")
        del_res = await api.call(api.player_delete, body={"user_id": "10001"})
        assert "已彻底删除" in del_res["message"]
        assert await plugin.db.async_get_total_players() == 0

    try:
        asyncio.run(scenario())
    finally:
        asyncio.run(plugin.terminate())


def test_frontend_backend_bindings_static(tmp_path):
    """静态校验前端 app.js 的所有 API 调用与 data-action 绑定 100% 闭环。"""
    plugin, _ = load_plugin(tmp_path)
    try:
        route_map = {(ep, method) for ep, method, _, _ in plugin.admin_api.routes()}
    finally:
        asyncio.run(plugin.terminate())

    js_text = (PLUGIN_ROOT / "views" / "dashboard" / "app.js").read_text(encoding="utf-8")

    # 1. 所有 get('...') 和 post('...') 都必须在后端路由中存在（排除 fd.get(...) 等方法调用）
    for ep in set(re.findall(r"(?<!\.)\bget\('([^']+)'", js_text)):
        assert (ep, "GET") in route_map, f"前端调用了不存在的 GET 接口: {ep}"
    for ep in set(re.findall(r"(?<!\.)\bpost\('([^']+)'", js_text)):
        assert (ep, "POST") in route_map, f"前端调用了不存在的 POST 接口: {ep}"

    # 2. 所有 data-action="..." 都必须在 handleAction 的 switch 中有对应 case
    actions_used = set(re.findall(r'data-action="([^"]+)"', js_text))
    actions_handled = set(re.findall(r"case '([^']+)':", js_text))
    missing_handlers = actions_used - actions_handled
    assert not missing_handlers, f"前端存在未绑定的 data-action: {missing_handlers}"

    # 3. 缓存键一致性检查
    html_text = (PLUGIN_ROOT / "views" / "dashboard" / "index.html").read_text(encoding="utf-8")
    js_ver = re.search(r"const ASSET_VERSION = '([^']+)'", js_text)
    assert js_ver is not None
    assert f"?v={js_ver.group(1)}" in html_text
