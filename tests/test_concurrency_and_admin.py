"""同一玩家连发指令、注册选择、跨会话战斗与后台修改的回归测试。"""

import asyncio

import pytest

from astrbot_stub import SESSIONS, FakeEvent, dispatch, send_text
from test_gameplay_rules import NO_LOOT, cast, game, make, register, text, wild
from test_tower_and_pvp import current, join, sender, solo


# ==================== 排队执行 ====================

def test_commands_of_one_player_run_one_by_one(tmp_path, monkeypatch):
    with game(tmp_path, NO_LOOT) as plugin:
        from astrbot_plugin_spirit.handlers import auto_battle

        monkeypatch.setattr(auto_battle, "RARE_STARS", 9)

        async def scenario():
            await register(plugin, level=40)
            pm, send = plugin.player_manager, solo(plugin)
            await pm.update_player("u", {"tower_floor": 5})

            # 同时签到五次只有一次成功
            out = await asyncio.gather(*(send("精灵签到") for _ in range(5)))
            assert sum("签到成功" in o for o in out) == 1
            assert (await pm.get_inventory("u"))["每日签到宝箱"] == 1

            # 同时开三场只开一场，体力只扣一次
            stamina = (await pm.get_player("u"))["stamina"]
            out = await asyncio.gather(send("精灵爬塔"), send("精灵历练"), send("精灵爬塔"))
            assert sum("正在战斗中" in o for o in out) == 2
            assert (await pm.get_player("u"))["stamina"] == stamina - 10
            await send("精灵退出")

            # 连打期间的其他指令排队等待，不会打断或覆盖
            out = await asyncio.gather(send("精灵爬塔 3 5"), send("精灵退出"), send("精灵状态"))
            assert "连打 5 场，胜 5 场" in out[0]
            assert "没有在战斗中" in out[1] and "Lv." in out[2]
            assert not plugin.player_lock("u").locked()

        asyncio.run(scenario())


def test_catch_and_kill_cannot_both_settle(tmp_path, monkeypatch):
    with game(tmp_path, {**NO_LOOT, "battle_settings": {"catch_rate_multiplier": 20}}) as plugin:
        async def scenario():
            await register(plugin, level=100)
            pm, send = plugin.player_manager, solo(plugin)
            await pm.add_item("u", "大师球", 5)
            await pm.update_player("u", {"stamina": 100})
            await send("精灵历练")
            before = await pm.get_player("u")
            current(plugin).enemy_monster["current_hp"] = 1
            await asyncio.gather(send("精灵捕捉 大师球"), send("精灵技能 1"), send("精灵捕捉 大师球"))
            after = await pm.get_player("u")
            caught = len(await pm.get_monsters("u")) - 1
            assert caught + after["wins"] - before["wins"] <= 1
            assert (await pm.get_inventory("u"))["大师球"] >= 3

        asyncio.run(scenario())


def test_lock_is_released_after_error_or_abandoned_reply(tmp_path, monkeypatch):
    with game(tmp_path, NO_LOOT) as plugin:
        async def scenario():
            await register(plugin)
            gen = plugin.cmd_info(FakeEvent("u"))
            await anext(gen)
            assert plugin.player_lock("u").locked()
            await gen.aclose()
            del gen
            await asyncio.sleep(0.01)
            assert not plugin.player_lock("u").locked()

            async def broken(*_):
                raise RuntimeError("boom")

            monkeypatch.setattr(plugin.player_manager, "get_player_info_text", broken)
            assert "执行出错" in await solo(plugin)("精灵状态")
            assert not plugin.player_lock("u").locked()

        asyncio.run(scenario())


# ==================== 注册 ====================

def test_starter_choice_only_accepts_the_player(tmp_path):
    with game(tmp_path, {"game_settings": {"max_stamina": 150}}) as plugin:
        async def scenario():
            pm = plugin.player_manager

            def event(uid, message=""):
                return FakeEvent(uid, message, sender_name="", umo="test:group:g")

            start = asyncio.create_task(send_text(plugin, event("a"), "精灵注册"))
            while not SESSIONS:
                await asyncio.sleep(0)
            assert not await dispatch(event("b", "2"))  # 其他人的消息不受影响
            assert await pm.get_monsters("a") == []
            assert not plugin.player_lock("a").locked()  # 等待选择时不占锁
            assert await dispatch(event("a", "3"))
            await start
            assert [m["name"] for m in await pm.get_monsters("a")] == ["青叶狐"]
            player = await pm.get_player("a")
            assert player["name"] == "a" and player["stamina"] == player["max_stamina"] == 150

        asyncio.run(scenario())


def test_double_registration_gives_one_starter(tmp_path):
    with game(tmp_path) as plugin:
        async def scenario():
            pm = plugin.player_manager
            groups = [FakeEvent("a", umo=f"test:group:g{i}") for i in range(3)]
            tasks = [asyncio.create_task(send_text(plugin, e, "精灵注册")) for e in groups]
            while len(SESSIONS) < 3:
                await asyncio.sleep(0)
            choices = [FakeEvent("a", "1", umo=e.unified_msg_origin) for e in groups]
            await asyncio.gather(*(dispatch(c) for c in choices))
            out = [text(o) for o in await asyncio.gather(*tasks)]
            assert len(await pm.get_monsters("a")) == 1
            assert (await pm.get_inventory("a"))["新手大礼包"] == 1
            assert sum("已经有精灵" in text(c.sent) for c in choices) == 2
            assert not any("超时" in o for o in out)

            late = asyncio.create_task(send_text(plugin, FakeEvent("b"), "精灵注册"))
            assert "超时" in text(await late)

        asyncio.run(scenario())


# ==================== 战斗与会话 ====================

def test_battle_in_other_session_is_kept(tmp_path):
    with game(tmp_path, NO_LOOT) as plugin:
        async def scenario():
            await register(plugin, level=20)
            here = solo(plugin)
            await here("精灵历练")

            async def there(message):
                return text(await send_text(plugin, FakeEvent("u", umo="test:private:u"), message))

            for command in ("精灵技能 1", "精灵自动战斗", "精灵捕捉", "精灵历练"):
                assert "其他会话" in await there(command)
            assert "没有在战斗中" not in await here("精灵技能 9")
            assert "已退出" in await there("精灵退出")

        asyncio.run(scenario())


def test_stale_battle_state_is_cleared_on_load(tmp_path):
    with game(tmp_path) as plugin:
        async def scenario():
            await register(plugin)
            await solo(plugin)("精灵爬塔")

        asyncio.run(scenario())
        assert plugin.db.get_game_state("u")[0] == "battling"
    with game(tmp_path) as plugin:
        assert plugin.db.get_game_state("u") == ("", {})


def test_pvp_waits_for_busy_challenger(tmp_path):
    with game(tmp_path, NO_LOOT) as plugin:
        async def scenario():
            send = sender(plugin)
            await join(plugin, "a", "小明", [("烈焰龙", 20)])
            await join(plugin, "b", "小红", [("青叶狐", 20)])
            await send("a", "精灵切磋", mentions=("b",))
            async with plugin.player_lock("a"):
                assert "其他操作" in await send("b", "精灵切磋 接受")
            assert "切磋开始" in await send("b", "精灵切磋 接受")

        asyncio.run(scenario())


def test_confusion_drain_and_struggle(tmp_path, monkeypatch):
    with game(tmp_path) as plugin:
        battle = wild(plugin, "烈焰龙", "岩石巨人", level=50)
        me, foe = battle.player_monster, battle.enemy_monster
        skills = plugin.game_config._cache["skills"]
        skills["迷魂"] = {"name": "迷魂", "type": "normal", "category": "status", "power": 0,
                        "effects": [{"type": "confuse", "duration": 2}]}
        skills["吸取"] = {"name": "吸取", "type": "grass", "category": "special", "power": 60,
                        "effects": [{"type": "drain", "value": 50}]}
        assert any("混乱" in m for m in cast(plugin, battle, "迷魂")["messages"])
        monkeypatch.setattr("random.random", lambda: 0.0)
        hp, mine = foe["current_hp"], me["current_hp"]
        assert "误伤" in text(cast(plugin, battle, "撞击", False)["messages"])
        assert foe["current_hp"] < hp and me["current_hp"] == mine
        monkeypatch.undo()

        me["current_hp"] = 1
        out = cast(plugin, battle, "吸取")
        while out.get("is_missed"):
            out = cast(plugin, battle, "吸取")
        assert me["current_hp"] == 1 + out["damage"] // 2
        me["current_hp"] = 10
        cast(plugin, battle, "撞击")  # 只对吸血技能本次生效
        assert me["current_hp"] == 10

        # 没有技能的精灵用挣扎
        me["skills"] = []
        assert "挣扎" in plugin.battle_system.get_skill_menu_text(battle)
        assert "挣扎" in text(cast(plugin, battle, "struggle")["messages"])


def test_bag_order_and_shrunk_team_limit(tmp_path):
    with game(tmp_path) as plugin:
        async def scenario():
            team = await join(plugin, "u", "甲", [("烈焰龙", 9), ("水灵精", 9), ("青叶狐", 9)])
            spare = [make(plugin, "岩石巨人", lv) for lv in range(5, 12)]
            pm = plugin.player_manager
            for m in spare:
                await pm.add_monster("u", m)
            order = [m["instance_id"] for m in await pm.get_monsters("u")]
            assert order == [m.instance_id for m in (*team, *spare)]

            plugin.player_manager.MAX_TEAM_SIZE = 1
            assert "已下阵" in await solo(plugin)("精灵下阵 1")
            assert len(await pm.get_team("u")) == 2

        asyncio.run(scenario())


def test_partial_item_name_prefers_owned(tmp_path):
    with game(tmp_path) as plugin:
        find = plugin.game_config.find_item
        assert find("球", ["治愈球"])["id"] == "治愈球"
        assert find("治疗药水", ["大体力药水"])["id"] == "治疗药水"
        assert find("不存在的东西") is None and find("") is None


# ==================== 后台 ====================

def test_admin_edits_are_safe(tmp_path):
    with game(tmp_path, NO_LOOT) as plugin:
        api = plugin.admin_api
        error = type(api).call.__globals__["ApiError"]

        async def scenario():
            mine = await register(plugin, level=30)
            pm, send = plugin.player_manager, solo(plugin)

            async def call(name, **body):
                return await api.call(getattr(api, name), body={"user_id": "u", **body})

            async def monster():
                return (await api.call(api.player_assets, query={"user_id": "u"}))["monsters"][0]

            # 性格显示真实值；降级时按比例换算血量并清空经验，不会报错
            plugin.db.update_monster(mine.instance_id, {**mine.to_dict(), "nature_id": "adamant", "exp": 8000})
            row = await monster()
            assert row["nature"] == "adamant"
            await call("player_monster_update", instance_id=mine.instance_id, level=5,
                       nickname="", current_hp=row["current_hp"])
            row = await monster()
            assert row["level"] == 5 and row["exp"] == 0 and row["current_hp"] == row["max_hp"]

            with pytest.raises(error):  # 不能改到别人的精灵
                await api.call(api.player_monster_update, body={"user_id": "x", "instance_id": mine.instance_id})

            # 调低体力后不会立即恢复
            await pm.update_player("u", {"last_stamina_update": "2020-01-01 00:00:00"})
            await call("player_adjust", stamina_delta=-60)
            assert (await pm.get_player("u"))["stamina"] == 40

            # 战斗中不能修改精灵；重置后可以
            await send("精灵历练")
            for name in ("player_monsters_heal", "player_monster_update", "player_monster_delete"):
                with pytest.raises(error, match="战斗中"):
                    await call(name, instance_id=mine.instance_id)
            await call("player_reset_state")
            await pm.add_item("u", "龙之鳞片", 1)
            await send("精灵使用 龙之鳞片 1")
            await call("player_monster_delete", instance_id=mine.instance_id)
            assert (await pm.get_inventory("u"))["龙之鳞片"] == 1

            # 新建玩家的模板写错时不留下半个账号
            with pytest.raises(error):
                await api.call(api.player_create, body={"user_id": "n", "name": "n", "starter_monster_id": "无"})
            assert not await pm.player_exists("n")

        asyncio.run(scenario())


def test_admin_config_validation(tmp_path):
    with game(tmp_path) as plugin:
        api = plugin.admin_api
        error = type(api).call.__globals__["ApiError"]

        async def scenario():
            async def save(kind, item_id, data, is_new=False):
                return await api.call(api.config_save, body={"kind": kind, "id": item_id, "data": data, "is_new": is_new})

            base = {**plugin.game_config.monsters["烈焰龙"], "evolution_to": "炎魔龙", "evolution_level": 30}
            await save("monsters", "烈焰龙", {**base, "wild_level": "7", "wild_weight": "0"})
            assert plugin.game_config.monsters["烈焰龙"]["wild_level"] == 7
            await save("monsters", "烈焰龙", {**base, "wild_level": "", "wild_weight": ""})
            assert not {"wild_level", "wild_weight"} & set(plugin.game_config.monsters["烈焰龙"])
            for bad in ({"learnable_skills": {"十": "撞击"}}, {"learnable_skills": {"9": ["撞击"]}}):
                with pytest.raises(error):
                    await save("monsters", "烈焰龙", {**base, **bad})
            with pytest.raises(error):
                await save("skills", "撞击", {"name": "撞击", "type": "normal", "effects": ["burn"]})
            with pytest.raises(error):
                await save("items", "新 道具", {"name": "新道具"}, is_new=True)
            # 面板把读到的捕捉参数原样提交回来应能保存
            catch = (await api.call(api.config_list, query={"kind": "catch_config"}))["data"]
            await api.call(api.config_catch_save, body={"ball_multipliers": catch["ball_multipliers"]})
            assert plugin.game_config.catch_config["ball_multipliers"] == catch["ball_multipliers"]
            with pytest.raises(error):
                await api.call(api.config_catch_save, body={"ball_multipliers": {"精灵球": "很多"}})

        asyncio.run(scenario())
