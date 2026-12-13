"""精灵世界核心玩法、指令规范、配置同步与缺陷回归测试。"""

from __future__ import annotations

import asyncio
import json
import re
import sys
from pathlib import Path

from astrbot_stub import FakeEvent, FakeImage, load_plugin, run_cmd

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
    assert not any(k.endswith("_timeout") for k in schema["battle_settings"]["items"])
    assert "game_action_prefix" not in schema["map_settings"]["items"]
    assert set(schema.keys()) == {"game_settings", "daily_reward", "battle_settings", "map_settings", "debug"}

    reqs = (PLUGIN_ROOT / "requirements.txt").read_text(encoding="utf-8").lower()
    assert "fastapi" not in reqs
    assert "uvicorn" not in reqs
    assert "pillow" in reqs


def test_commands_prefix_and_no_admin_commands(tmp_path, monkeypatch):
    plugin, ctx = load_plugin(tmp_path)
    try:
        cls = type(plugin)
        cmd_names = []
        aliases = []
        regex_patterns = []
        event_listeners = []
        for attr in dir(cls):
            fn = getattr(cls, attr, None)
            if hasattr(fn, "_cmd_name"):
                cmd_names.append(fn._cmd_name)
                aliases.extend(fn._cmd_alias)
            if hasattr(fn, "_regex_pattern"):
                regex_patterns.append(fn._regex_pattern)
            if hasattr(fn, "_event_message_type"):
                event_listeners.append(attr)

        # 28 条标准指令 + 1 条坐标正则，无全局监听器
        assert len(cmd_names) == 28
        assert regex_patterns == [r"^[A-Ha-h][1-8]$"]
        assert event_listeners == []
        for name in cmd_names + aliases:
            assert name.startswith("精灵"), f"指令 {name} 未以「精灵」开头"

        # 确认正式战斗指令均已注册
        for expected in ("精灵技能", "精灵捕捉", "精灵道具", "精灵切换", "精灵退出"):
            assert expected in cmd_names
        for removed in ("精灵1", "精灵2", "精灵3", "精灵4", "精灵离开", "精灵逃跑"):
            assert removed not in cmd_names + aliases

        # 确认已删除两个原管理员指令、精灵物品及已移除别名
        assert "精灵物品" not in cmd_names + aliases
        assert "精灵重载配置" not in cmd_names
        assert "精灵统计" not in cmd_names
        assert "重载配置" not in cmd_names
        assert "统计" not in cmd_names
        assert "精灵我" not in cmd_names + aliases
        assert "精灵信息" not in cmd_names + aliases

        # 精灵帮助返回一张 PNG，图中指令与实际注册的指令完全一致
        from astrbot_plugin_spirit.draw.help import HELP_SECTIONS

        img_res = asyncio.run(run_cmd(plugin.cmd_help(FakeEvent("u1"))))
        assert len(img_res) == 1 and isinstance(img_res[0][0], FakeImage)
        assert img_res[0][0].data.startswith(b"\x89PNG")
        listed = [cmd.split()[0] for _, cmds in HELP_SECTIONS for cmd, _ in cmds if cmd.startswith("精灵")]
        assert sorted(listed) == sorted(cmd_names)

        # 图片渲染失败时降级为文本，文案不含旧指令组格式、已移除指令或管理员指令
        def _broken(prefix):
            raise OSError("font missing")

        monkeypatch.setattr(sys.modules["astrbot_plugin_spirit.handlers.player_handlers"], "get_help_image_bytes", _broken)
        help_res = asyncio.run(run_cmd(plugin.cmd_help(FakeEvent("u1"))))
        help_text = "\n".join(map(str, help_res))
        assert "/精灵 " not in help_text
        assert "精灵物品" not in help_text
        assert "精灵我" not in help_text
        assert "精灵信息" not in help_text
        assert "重载配置" not in help_text
        assert "统计" not in help_text
        assert "有bug" not in help_text
        assert "精灵战斗" in help_text
        assert "精灵切换" in help_text
        assert "精灵道具" in help_text
        assert "精灵退出" in help_text
        assert "精灵离开" not in help_text and "精灵逃跑" not in help_text and "精灵1" not in help_text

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


def test_quick_battle_and_registered_battle_commands(tmp_path):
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

            # 0. 非战斗态发战斗指令给出清晰提示
            idle_out = await run_cmd(plugin.cmd_exit(FakeEvent("u2", "精灵退出")))
            assert "没有在探索或战斗中" in str(idle_out[0])

            # 1. 发起快速野外战斗（原版此处必崩溃）
            ev_start = FakeEvent("u2", "精灵战斗", is_wake=True, consumed_prefix="/")
            out = await run_cmd(plugin.cmd_battle(ev_start))
            assert any("战斗开始" in str(x) for x in out)
            st, _ = await plugin.db.async_get_game_state("u2")
            assert st == "battling"

            # 2. 战斗中查看道具列表（精灵道具）、捕捉列表（精灵捕捉）、切换列表（精灵切换）
            item_out = await run_cmd(plugin.cmd_battle_item(FakeEvent("u2", "精灵道具")))
            assert "没有可在战斗中使用的道具" in str(item_out[0])
            switch_out = await run_cmd(plugin.cmd_battle_switch(FakeEvent("u2", "精灵切换")))
            assert "没有其他可切换" in str(switch_out[0])

            # 3. 不填序号给出提示，「精灵技能 1」释放第 1 个技能（开启 auto_win 必然一击获胜）
            no_idx = await run_cmd(plugin.cmd_battle_skill(FakeEvent("u2", "精灵技能")))
            assert "精灵技能 1" in str(no_idx[0])
            ev_atk = FakeEvent("u2", "精灵技能 1", is_wake=True, consumed_prefix="/")
            out2 = await run_cmd(plugin.cmd_battle_skill(ev_atk, 1))
            assert any("战斗胜利" in str(x) for x in out2)
            st2, _ = await plugin.db.async_get_game_state("u2")
            assert st2 == ""

            # 4. 再次开战并用「精灵退出」退出战斗
            await run_cmd(plugin.cmd_battle(FakeEvent("u2", "精灵战斗", is_wake=True, consumed_prefix="/")))
            leave_out = await run_cmd(plugin.cmd_exit(FakeEvent("u2", "精灵退出", is_wake=True, consumed_prefix="/")))
            assert any("退出" in str(x) for x in leave_out)
            st3, _ = await plugin.db.async_get_game_state("u2")
            assert st3 == ""

        asyncio.run(scenario())
    finally:
        asyncio.run(plugin.terminate())


def test_merged_bag_forward_and_coord_regex(tmp_path):
    from astrbot_stub import FakeNodes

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

            # 购买全满药水与精灵球，测试合并背包一页看全 & 分类筛选 & QQ合并转发
            await plugin.player_manager.add_currency("u3", coins=5000)
            buy_out = await run_cmd(plugin.cmd_buy(FakeEvent("u3"), "全满药水", 1))
            assert "购买成功" in buy_out[0]
            await run_cmd(plugin.cmd_buy(FakeEvent("u3"), "精灵球", 5))

            bag_all = await run_cmd(plugin.cmd_bag(FakeEvent("u3")))
            assert "我的精灵" in str(bag_all[0])
            assert "我的物品" in str(bag_all[0])
            assert "水灵精" in str(bag_all[0])
            assert "精灵球 x5" in str(bag_all[0])

            bag_m = await run_cmd(plugin.cmd_bag(FakeEvent("u3"), "精灵"))
            assert "我的精灵" in str(bag_m[0]) and "我的物品" not in str(bag_m[0])

            bag_i = await run_cmd(plugin.cmd_bag(FakeEvent("u3"), "物品"))
            assert "我的物品" in str(bag_i[0]) and "我的精灵" not in str(bag_i[0])

            # 添加更多精灵使行数超阈值，验证 QQ(aiocqhttp) 平台自动转为合并转发
            for _ in range(10):
                extra = MonsterInstance.from_template(tpl, level=5, config_manager=plugin.game_config)
                await plugin.player_manager.add_monster("u3", extra)
            qq_bag = await run_cmd(plugin.cmd_bag(FakeEvent("u3", platform_name="aiocqhttp")))
            assert isinstance(qq_bag[0], list) and isinstance(qq_bag[0][0], FakeNodes)

            # 使用全满药水回满 HP（回归测试）
            use_out = await run_cmd(plugin.cmd_use_item(FakeEvent("u3"), "全满药水", 1))
            assert "全满药水" in use_out[0]
            ms = await plugin.player_manager.get_monsters("u3")
            assert ms[0]["current_hp"] == ms[0]["max_hp"]

            # 非探索态发坐标正则，应静默忽略
            ev_idle_coord = FakeEvent("u3", "A1", is_wake=True, consumed_prefix="/")
            assert await run_cmd(plugin.cmd_move_coord(ev_idle_coord)) == []
            assert ev_idle_coord.stopped is False

            # 探索进入、未唤醒坐标忽略、唤醒坐标响应与离开状态清理
            exp_out = await run_cmd(plugin.cmd_explore(FakeEvent("u3"), "新手森林"))
            assert any("新手森林" in str(x) for x in exp_out)
            st, _ = await plugin.db.async_get_game_state("u3")
            assert st == "exploring"

            ev_unwaked = FakeEvent("u3", "A1", is_wake=False)
            assert await run_cmd(plugin.cmd_move_coord(ev_unwaked)) == []
            assert ev_unwaked.stopped is False

            ev_waked = FakeEvent("u3", "A1", is_wake=True, consumed_prefix="/")
            move_out = await run_cmd(plugin.cmd_move_coord(ev_waked))
            assert len(move_out) >= 1
            assert ev_waked.stopped is True

            # 探索中遇敌（含首领战）：第一次退出只离开战斗并回到地图，第二次才结算离开地图
            for is_boss in (False, True):
                data = {"from_explore": True, "region_id": "r", "region_name": "新手森林", "is_boss": is_boss}
                if is_boss:
                    data["boss_id"] = next(iter(plugin.game_config.bosses))
                else:
                    data["monster_data"] = m.to_dict()
                await plugin.db.async_set_game_state("u3", "battling", data)
                await run_cmd(plugin.battle_handlers.start_battle_from_state(FakeEvent("u3"), "u3"))
                assert plugin.battle_handlers.get_active_battle("test:group:1001", "u3")
                # 换个会话发送也能退出
                out = await run_cmd(plugin.cmd_exit(FakeEvent("u3", "精灵退出", umo="test:private:u3")))
                assert "已退出当前战斗，回到探索地图" in str(out[0])
                assert not plugin.battle_handlers.get_active_battle("test:group:1001", "u3")
                assert plugin.world_manager.get_active_map("u3") is not None
                st_mid, st_data = await plugin.db.async_get_game_state("u3")
                assert st_mid == "exploring" and st_data["region_name"] == "新手森林"

            leave_out = await run_cmd(plugin.cmd_exit(FakeEvent("u3")))
            assert "探索完成" in str(leave_out[0])
            assert plugin.world_manager.get_active_map("u3") is None
            st_after, _ = await plugin.db.async_get_game_state("u3")
            assert st_after == ""

        asyncio.run(scenario())
    finally:
        asyncio.run(plugin.terminate())
