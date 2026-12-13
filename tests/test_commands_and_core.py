"""精灵世界核心玩法、指令规范、配置同步与缺陷回归测试。"""

from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path

from astrbot_stub import FakeEvent, load_plugin, run_cmd

PLUGIN_ROOT = Path(__file__).resolve().parent.parent


def test_metadata_and_schema_integrity():
    meta_text = (PLUGIN_ROOT / "metadata.yaml").read_text(encoding="utf-8")
    assert "name: astrbot_plugin_spirit" in meta_text
    assert "display_name: 精灵对战" in meta_text
    assert "category: game" in meta_text
    assert "version: v1.0.0" in meta_text
    assert "name: dashboard" in meta_text
    assert "target: plugin_page" in meta_text

    zh_i18n = json.loads((PLUGIN_ROOT / ".astrbot-plugin" / "i18n" / "zh-CN.json").read_text(encoding="utf-8"))
    en_i18n = json.loads((PLUGIN_ROOT / ".astrbot-plugin" / "i18n" / "en-US.json").read_text(encoding="utf-8"))
    assert "dashboard" in zh_i18n["views"]
    assert "dashboard" in en_i18n["views"]

    schema = json.loads((PLUGIN_ROOT / "_conf_schema.json").read_text(encoding="utf-8"))
    assert "web_admin" not in schema
    assert "command_prefix" not in schema
    assert "game_action_prefix" not in schema["map_settings"]["items"]
    assert set(schema.keys()) == {"game_settings", "daily_reward", "battle_settings", "map_settings", "debug"}

    reqs = (PLUGIN_ROOT / "requirements.txt").read_text(encoding="utf-8").lower()
    assert "fastapi" not in reqs
    assert "uvicorn" not in reqs
    assert "pillow" in reqs


def test_commands_prefix_and_no_admin_commands(tmp_path):
    plugin, ctx = load_plugin(tmp_path)
    try:
        cls = type(plugin)
        cmd_names = []
        aliases = []
        for attr in dir(cls):
            fn = getattr(cls, attr, None)
            if hasattr(fn, "_cmd_name"):
                cmd_names.append(fn._cmd_name)
                aliases.extend(fn._cmd_alias)

        assert len(cmd_names) == 24
        for name in cmd_names + aliases:
            assert name.startswith("精灵"), f"指令 {name} 未以「精灵」开头"

        # 确认已删除两个原管理员指令及已移除别名
        assert "精灵重载配置" not in cmd_names
        assert "精灵统计" not in cmd_names
        assert "重载配置" not in cmd_names
        assert "统计" not in cmd_names
        assert "精灵我" not in cmd_names + aliases
        assert "精灵信息" not in cmd_names + aliases

        # 确认帮助文案不含旧指令组格式、已移除别名或管理员指令
        help_res = asyncio.run(run_cmd(plugin.cmd_help(FakeEvent("u1"))))
        help_text = "\n".join(map(str, help_res))
        assert "/精灵 " not in help_text
        assert "精灵我" not in help_text
        assert "精灵信息" not in help_text
        assert "重载配置" not in help_text
        assert "统计" not in help_text
        assert "有bug" not in help_text
        assert "精灵战斗" in help_text

        # 确认已注册 WebUI 接口
        assert len(ctx.registered_web_apis) >= 20
    finally:
        asyncio.run(plugin.terminate())


def test_config_injection_and_sign_in_bounds(tmp_path):
    cfg = {
        "game_settings": {
            "stamina_recovery_minutes": 3,
            "max_stamina": 150,
            "max_team_size": 5,
            "max_monster_capacity": 80,
            "heal_cost": 50,
            "battle_stamina_cost": 4,
        },
        "daily_reward": {
            "enabled": True,
            "coins_min": 500,
            "coins_max": 200,  # 故意反填，校验自动兜底
            "exp_min": 40,
            "exp_max": 10,
            "stamina_reward": 25,
        },
        "battle_settings": {
            "exp_multiplier": 2.0,
            "coin_multiplier": 1.5,
            "catch_rate_multiplier": 1.8,
        },
        "map_settings": {
            "default_map_size": "small",
            "fog_of_war": False,
        },
        "debug": {
            "auto_win": True,
            "show_damage_details": True,
            "show_hidden_cells": True,
        },
    }
    plugin, _ = load_plugin(tmp_path, cfg)
    try:
        assert plugin.player_manager.MAX_TEAM_SIZE == 5
        assert plugin.player_manager.MAX_MONSTER_CAPACITY == 80
        assert plugin.player_manager.STAMINA_RECOVERY_MINUTES == 3
        assert plugin.world_manager.fog_of_war is False
        assert plugin.world_manager.default_map_size == "small"
        assert plugin.battle_system.catch_rate_multiplier == 1.8
        assert plugin.battle_system.auto_win is True
        assert plugin.get_command_prefix() == "/"

        async def scenario():
            await plugin.player_manager.create_player("u1", "小智")
            res = await run_cmd(plugin.cmd_sign(FakeEvent("u1")))
            assert "签到成功" in res[0]
            res2 = await run_cmd(plugin.cmd_sign(FakeEvent("u1")))
            assert "已经签到过" in res2[0]

        asyncio.run(scenario())
    finally:
        asyncio.run(plugin.terminate())


def test_quick_battle_and_leave_regression(tmp_path):
    plugin, _ = load_plugin(
        tmp_path,
        {"debug": {"auto_win": True}},
    )
    try:
        async def scenario():
            from astrbot_plugin_spirit.core.monster import MonsterInstance

            await plugin.player_manager.create_player("u2", "小霞")
            tpl = plugin.game_config.get_item("monsters", "烈焰龙")
            m = MonsterInstance.from_template(tpl, level=10, config_manager=plugin.game_config)
            await plugin.player_manager.add_monster("u2", m)
            await plugin.player_manager.set_team("u2", [m.instance_id])

            # 1. 发起快速野外战斗（原版此处必崩溃）
            ev_start = FakeEvent("u2", "精灵战斗", is_wake=True, consumed_prefix="/")
            out = await run_cmd(plugin.cmd_battle(ev_start))
            assert any("战斗开始" in str(x) for x in out)
            st, _ = await plugin.db.async_get_game_state("u2")
            assert st == "battling"

            # 2. 战斗中普通未唤醒消息 & 其他指令应自动放行、不被吞掉
            ev_chat = FakeEvent("u2", "1", is_wake=False)
            assert await run_cmd(plugin.handle_game_action(ev_chat)) == []
            assert ev_chat.stopped is False

            ev_other_cmd = FakeEvent("u2", "精灵背包", is_wake=True, consumed_prefix="/")
            assert await run_cmd(plugin.handle_game_action(ev_other_cmd)) == []
            assert ev_other_cmd.stopped is False

            ev_ai_chat = FakeEvent("u2", "今天天气怎么样", is_wake=True)
            assert await run_cmd(plugin.handle_game_action(ev_ai_chat)) == []
            assert ev_ai_chat.stopped is False

            # 3. 发送全局前缀技能指令（AstrBot 剥离 `/` 后 message_str="1", is_wake=True）击败野生精灵
            ev_atk = FakeEvent("u2", "1", is_wake=True, consumed_prefix="/")
            out2 = await run_cmd(plugin.handle_game_action(ev_atk))
            assert any("战斗胜利" in str(x) for x in out2)
            assert ev_atk.stopped is True
            st2, _ = await plugin.db.async_get_game_state("u2")
            assert st2 == ""

            # 4. 再次开战并用「精灵离开」脱困
            await run_cmd(plugin.cmd_battle(FakeEvent("u2", "精灵战斗", is_wake=True, consumed_prefix="/")))
            leave_out = await run_cmd(plugin.cmd_leave(FakeEvent("u2", "精灵离开", is_wake=True, consumed_prefix="/")))
            assert any("退出" in str(x) for x in leave_out)
            st3, _ = await plugin.db.async_get_game_state("u2")
            assert st3 == ""

        asyncio.run(scenario())
    finally:
        asyncio.run(plugin.terminate())


def test_explore_leave_clears_state_and_shop_full_heal(tmp_path):
    plugin, _ = load_plugin(tmp_path, {"map_settings": {"fog_of_war": False}})
    try:
        async def scenario():
            from astrbot_plugin_spirit.core.monster import MonsterInstance

            await plugin.player_manager.create_player("u3", "小刚")
            tpl = plugin.game_config.get_item("monsters", "水灵精")
            m = MonsterInstance.from_template(tpl, level=10, config_manager=plugin.game_config)
            m.current_hp = 5
            await plugin.player_manager.add_monster("u3", m)
            await plugin.player_manager.set_team("u3", [m.instance_id])

            # 购买全满药水并使用，应回满 HP（回归测试）
            await plugin.player_manager.add_currency("u3", coins=5000)
            buy_out = await run_cmd(plugin.cmd_buy(FakeEvent("u3"), "全满药水", 1))
            assert "购买成功" in buy_out[0]
            use_out = await run_cmd(plugin.cmd_use_item(FakeEvent("u3"), "全满药水", 1))
            assert "全满药水" in use_out[0]
            ms = await plugin.player_manager.get_monsters("u3")
            assert ms[0]["current_hp"] == ms[0]["max_hp"]

            # 探索进入、非动作放行、快捷查看地图与离开状态清理
            exp_out = await run_cmd(plugin.cmd_explore(FakeEvent("u3"), "新手森林"))
            assert any("新手森林" in str(x) for x in exp_out)
            st, _ = await plugin.db.async_get_game_state("u3")
            assert st == "exploring"

            ev_noise = FakeEvent("u3", "修仙签到", is_wake=True, consumed_prefix="/")
            assert await run_cmd(plugin.handle_game_action(ev_noise)) == []
            assert ev_noise.stopped is False

            ev_unwaked = FakeEvent("u3", "A1", is_wake=False)
            assert await run_cmd(plugin.handle_game_action(ev_unwaked)) == []
            assert ev_unwaked.stopped is False

            ev_map = FakeEvent("u3", "地图", is_wake=True, consumed_prefix="/")
            map_out = await run_cmd(plugin.handle_game_action(ev_map))
            assert len(map_out) >= 1
            assert ev_map.stopped is True

            leave_out = await run_cmd(plugin.cmd_leave(FakeEvent("u3")))
            assert len(leave_out) >= 1
            st_after, _ = await plugin.db.async_get_game_state("u3")
            assert st_after == ""

        asyncio.run(scenario())
    finally:
        asyncio.run(plugin.terminate())
