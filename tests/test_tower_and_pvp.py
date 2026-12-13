"""无尽塔与玩家切磋的规则测试。"""

import asyncio
import random

import pytest

from astrbot_stub import FakeEvent, send_text
from test_gameplay_rules import NO_LOOT, game, make, register, text


def flat(out):
    """把 @ 与纯文本混合的消息也拼成一段文本"""
    parts = []
    for item in out:
        parts += [getattr(c, "text", f"@{getattr(c, 'qq', '')}") for c in item] if isinstance(item, list) else [str(item)]
    return "\n".join(parts)


async def join(plugin, uid, name, team):
    pm = plugin.player_manager
    await pm.create_player(uid, name)
    monsters = [make(plugin, species, level) for species, level in team]
    for m in monsters:
        await pm.add_monster(uid, m)
    await pm.set_team(uid, [m.instance_id for m in monsters])
    return monsters


# ==================== 无尽塔 ====================

async def finish_battle(plugin, send, limit=60):
    """一直放第 1 个技能直到战斗结束，返回最后的消息"""
    out = ""
    for _ in range(limit):
        out = await send("精灵技能 1")
        if not plugin.battle_handlers.has_active_battle("u"):
            return out
    raise AssertionError(out)


def solo(plugin):
    async def send(message):
        return text(await send_text(plugin, FakeEvent("u"), message))

    return send


def current(plugin):
    return next(iter(plugin.battle_handlers._active_battles.values()))


def test_floor_levels_bosses_and_endless_growth(tmp_path):
    with game(tmp_path) as plugin:
        from astrbot_plugin_spirit.core import tower

        config = plugin.game_config
        order = tower.boss_order(config)
        assert len(order) == 11 and order[0][0] == "森林守护者" and order[-1][0] == "混沌之主"
        last = len(order) * tower.BOSS_EVERY
        levels = [tower.floor_info(config, f)["level"] for f in range(1, last + 40)]
        assert levels[0] == 3 and levels == sorted(levels) and levels[-1] == 100
        for i, (boss_id, boss) in enumerate(order, 1):
            info = tower.floor_info(config, i * 10)
            assert info["boss_id"] == boss_id and info["level"] == boss["level"] and info["power"] == 1
            assert tower.boss_floor(config, boss_id) == i * 10
            assert not tower.floor_info(config, i * 10 - 1)["boss"]
        # 轮换之后首领从头出现，满级后仍逐层变强
        assert tower.floor_info(config, last + 10)["boss_id"] == "森林守护者"
        assert tower.floor_info(config, last + 10)["power"] > 1.5
        powers = [tower.floor_info(config, f)["power"] for f in (last + 11, last + 101, last + 1001)]
        assert 1 < powers[0] < powers[1] < powers[2]
        for floor in range(1, 400):
            assert all(config.get_item("items", i) for i, _ in tower.first_clear_reward(config, floor)["items"])
        assert all(config.get_item("items", i) for i, _ in tower.RARE_LOOT)
        assert all(config.get_item("items", i) for i in tower.COMMON_LOOT)


def test_wild_pool_rules(tmp_path):
    with game(tmp_path) as plugin:
        from astrbot_plugin_spirit.core import tower

        config = plugin.game_config
        # 每种精灵都能在塔里遇到，新手阶段只有低星
        reachable = set()
        for floor in range(1, 131):
            info = tower.floor_info(config, floor)
            if not info["boss"]:
                reachable |= set(tower.wild_pool(config, info["level"]))
        assert reachable == set(config.monsters)
        assert all(config.monsters[m]["rarity"] <= 3 for m in tower.wild_pool(config, 8))
        # 进化形态从进化等级开始出现，幼年形态过一段时间后消失
        assert tower.wild_range(config, "炎魔龙") == (30, 100)
        assert tower.wild_range(config, "烈焰龙") == (12, 45)
        # 稀有加成只作用于四星以上；后台可以指定等级与权重
        base, lucky = tower.wild_pool(config, 40), tower.wild_pool(config, 40, 2)
        assert lucky["光明鸟"] == 2 * base["光明鸟"] and lucky["星光蝶"] == base["星光蝶"]
        config.monsters["光明鸟"]["wild_level"] = 3
        config.monsters["星光蝶"]["wild_weight"] = 0
        assert "光明鸟" in tower.wild_pool(config, 5) and "星光蝶" not in tower.wild_pool(config, 40)


def test_tower_climb_replay_and_limits(tmp_path):
    with game(tmp_path, NO_LOOT) as plugin:
        async def scenario():
            await register(plugin, level=30)
            pm, send = plugin.player_manager, solo(plugin)
            before = await pm.get_player("u")
            for bad in ("精灵爬塔 2", "精灵爬塔 0", "精灵爬塔 随便", "精灵爬塔 ²"):
                assert "第 1~1 层" in await send(bad)
            out = await send("精灵爬塔")
            assert "无尽塔 · 第 1 层" in out and "Lv.3" in out and "精灵捕捉" in out
            assert "你正在战斗中" in await send("精灵爬塔")
            assert "战斗中不能" in await send("精灵治疗")
            foe = current(plugin).enemy_monster["level"]
            out = await send("精灵技能 1")
            # 首通奖励 60，战斗金币为野外的 4 倍
            assert "首次通过第 1 层" in out and "挑战第 2 层" in out
            after = await pm.get_player("u")
            assert after["tower_floor"] == 1 and after["stamina"] == before["stamina"] - 10
            assert after["coins"] - before["coins"] == 60 + 4 * (20 + 4 * foe)
            assert after["wins"] == 1

            # 重打已通过的层：有战斗奖励，没有首通奖励，进度不变
            assert "第 1 层（重打）" in await send("精灵爬塔 第1层")
            out = await send("精灵技能 1")
            assert "战斗胜利" in out and "首次通过" not in out
            assert (await pm.get_player("u"))["tower_floor"] == 1

            # 首领层：双倍体力、不能捕捉，通过前会提示
            await pm.update_player("u", {"tower_floor": 8, "stamina": 100, "diamonds": 0})
            await send("精灵爬塔")
            assert "挑战第 10 层（👹 森林守护者 Lv.15）" in await send("精灵技能 1")
            stamina = (await pm.get_player("u"))["stamina"]
            out = await send("精灵爬塔")
            assert "BOSS 森林守护者 Lv.15" in out and "精灵捕捉" not in out
            assert "无法捕捉" in await send("精灵捕捉 精灵球")
            assert (await pm.get_player("u"))["stamina"] == stamina - 20
            assert "首次击败" in await send("精灵技能 1")
            assert (await pm.get_player("u"))["tower_floor"] == 10

            # 放弃不掉层，体力不足不能挑战
            await send("精灵爬塔")
            assert "第 11 层挑战结束" in await send("精灵退出")
            assert (await pm.get_player("u"))["tower_floor"] == 10
            assert await plugin.db.async_get_game_state("u") == ("", {})
            await pm.update_player("u", {"stamina": 9})
            assert "体力不足" in await send("精灵爬塔")
            assert not plugin.battle_handlers.has_active_battle("u")

            out = await send("精灵排行 爬塔")
            assert "无尽塔排行榜" in out and "10 层" in out
            assert "无尽塔: 10 层" in await send("精灵状态")

        asyncio.run(scenario())


def test_tower_catch_counts_as_clear_and_drops_bonus_stats(tmp_path, monkeypatch):
    with game(tmp_path, NO_LOOT) as plugin:
        async def scenario():
            await register(plugin, level=100)
            pm, send = plugin.player_manager, solo(plugin)
            await pm.update_player("u", {"tower_floor": 304})
            await pm.add_item("u", "大师球", 1)
            await send("精灵爬塔")
            foe = current(plugin).enemy_monster
            boosted = dict(foe["stats"])
            monkeypatch.setattr(random, "random", lambda: 0.0)
            out = await send("精灵捕捉 大师球")
            assert "捕捉成功" in out and "首次通过第 305 层" in out
            caught = next(m for m in await pm.get_monsters("u") if not m["_is_in_team"])
            # 高层对手的额外属性不会带走
            assert caught["template_id"] == foe["template_id"] and caught["level"] == 100
            assert all(caught["stats"][k] < boosted[k] for k in boosted)
            assert caught["current_hp"] <= caught["max_hp"] < boosted["hp"]

        asyncio.run(scenario())


def test_tower_defeat_keeps_progress_and_hints_weakness(tmp_path):
    with game(tmp_path) as plugin:
        async def scenario():
            await register(plugin, level=5)
            pm, send = plugin.player_manager, solo(plugin)
            await pm.update_player("u", {"tower_floor": 49})
            await send("精灵爬塔")
            out = await finish_battle(plugin, send)
            assert "第 50 层挑战失败" in out and "对手害怕" in out and "草" in out
            player = await pm.get_player("u")
            assert player["tower_floor"] == 49 and player["losses"] == 1
            assert "没有可战斗的精灵" in await send("精灵爬塔")

        asyncio.run(scenario())


def test_auto_battle_plays_to_the_end(tmp_path):
    with game(tmp_path, NO_LOOT) as plugin:
        async def scenario():
            await join(plugin, "u", "甲", [("烈焰龙", 30), ("水灵精", 30)])
            pm, send = plugin.player_manager, solo(plugin)
            assert "没有在战斗中" in await send("精灵技能 自动")
            assert "精灵技能 自动" in await send("精灵爬塔")
            out = await send("精灵技能 自动")
            assert "自动战斗" in out and "击败了" in out and "首次通过第 1 层" in out and "战斗胜利" in out
            assert not plugin.battle_handlers.has_active_battle("u")
            assert (await pm.get_player("u"))["tower_floor"] == 1

            # 首领战同样可用；出战精灵倒下后由替补接着打，输了给出训练建议
            plugin.battle_system.auto_win = False
            await pm.update_player("u", {"tower_floor": 49, "stamina": 100})
            await send("精灵爬塔")
            first = current(plugin).player_monster
            first["current_hp"] = 0
            out = await send("精灵技能 自动")
            assert "败给了 沼泽巨兽" in out and out.count("💀") == 3 and "第 50 层挑战失败" in out
            assert "发送「精灵战斗 草」" in out
            assert not any(m["current_hp"] for m in await pm.get_team("u"))

        asyncio.run(scenario())


def test_auto_battle_picks_effective_skill_and_replacement(tmp_path):
    with game(tmp_path) as plugin:
        system, ai = plugin.battle_system, plugin.battle_system.ai_controller
        team = [make(plugin, s, 40).to_dict() for s in ("岩石巨人", "火焰猫", "花蕾鹿")]
        battle = system.create_wild_battle("u", team, make(plugin, "水滴龟", 40).to_dict())
        assert ai.pick_replacement(battle)["template_id"] == "花蕾鹿"
        team[2]["current_hp"] = 0
        assert ai.pick_replacement(battle)["template_id"] != "花蕾鹿"
        battle.player_active_index = 2
        team[2]["skills"] = ["撞击", "光合作用", "飞叶快刀"]
        assert ai.pick_player_skill(battle) == "飞叶快刀"
        team[2]["skills"] = ["光合作用"]
        assert ai.pick_player_skill(battle) == "光合作用"


def test_auto_battle_hands_over_after_turn_limit(tmp_path, monkeypatch):
    with game(tmp_path) as plugin:
        from astrbot_plugin_spirit.handlers import auto_battle

        async def scenario():
            await register(plugin, level=30)
            send = solo(plugin)
            monkeypatch.setattr(auto_battle, "TURN_LIMIT", 0)
            await send("精灵爬塔")
            out = await send("精灵技能 自动")
            assert "请手动继续" in out and "精灵退出" in out
            assert plugin.battle_handlers.has_active_battle("u")
            await send("精灵退出")
            out = await send("精灵战斗 3")
            assert "连打 0 场" in out and "请手动继续" in out
            assert plugin.battle_handlers.has_active_battle("u")

        asyncio.run(scenario())


def test_repeat_runs_only_on_cleared_normal_floors(tmp_path, monkeypatch):
    with game(tmp_path, NO_LOOT) as plugin:
        from astrbot_plugin_spirit.handlers import auto_battle

        monkeypatch.setattr(auto_battle, "RARE_STARS", 9)  # 不因遇到稀有精灵而停下

        async def scenario():
            await register(plugin, level=40)
            pm, send = plugin.player_manager, solo(plugin)
            await pm.update_player("u", {"tower_floor": 11, "stamina": 100})
            assert "还没有通过，不能连打" in await send("精灵爬塔 12 3")
            assert "有首领把守，不能连打" in await send("精灵爬塔 10 3")
            for bad in ("0", "11", "很多", "²"):
                assert "1~10" in await send(f"精灵爬塔 3 {bad}")
            before = await pm.get_player("u")
            assert before["stamina"] == 100

            out = await send("精灵爬塔 3 4次")
            after = await pm.get_player("u")
            assert "无尽塔第 3 层：连打 4 场，胜 4 场" in out and "首次通过" not in out
            assert f"💰{after['coins'] - before['coins']} 金币" in out
            assert after["wins"] == before["wins"] + 4 and after["tower_floor"] == 11
            assert not plugin.battle_handlers.has_active_battle("u")
            assert await plugin.db.async_get_game_state("u") == ("", {})

            # 体力不足提前停下；一场都打不了时只说明原因
            await pm.update_player("u", {"stamina": 25, "exp": 0})
            out = await send("精灵爬塔 3 5")
            assert "连打 2 场，胜 2 场" in out and "体力不足" in out
            assert (await pm.get_player("u"))["stamina"] == 5
            out = await send("精灵爬塔 3 5")
            assert out.startswith("❌ 体力不足") and "连打" not in out

            # 战败即停
            plugin.battle_system.auto_win = False
            await pm.update_player("u", {"tower_floor": 120, "stamina": 100})
            out = await send("精灵爬塔 119 5")
            assert "连打 1 场，胜 0 场" in out and "第 1 场败给了" in out and "挑战失败" in out
            assert (await pm.get_player("u"))["stamina"] == 90
            assert "没有可战斗的精灵" in await send("精灵爬塔 3 2")

        asyncio.run(scenario())


def test_repeat_runs_stop_for_unowned_rare_monster(tmp_path, monkeypatch):
    with game(tmp_path, NO_LOOT) as plugin:
        from astrbot_plugin_spirit.core import tower

        async def scenario():
            m = await register(plugin, level=60)
            pm, send = plugin.player_manager, solo(plugin)
            config = plugin.game_config
            rare = next(i for i, t in config.monsters.items() if t["rarity"] == 5 and i != m.template_id)
            monkeypatch.setattr(tower, "roll_wild", lambda *a: config.monsters[rare])
            await pm.update_player("u", {"tower_floor": 30, "stamina": 100})
            out = await send("精灵爬塔 21 5")
            assert "遇到还没有的 ⭐⭐⭐⭐⭐" in out and "精灵捕捉" in out and "连打 0 场" in out
            assert current(plugin).enemy_monster["template_id"] == rare
            assert (await plugin.db.async_get_game_state("u"))[1] == {"tower_floor": 21}
            await pm.add_item("u", "大师球", 1)
            current(plugin).enemy_monster["current_hp"] = 1
            monkeypatch.setattr(random, "random", lambda: 0.0)
            assert "捕捉成功" in await send("精灵捕捉 大师球")
            monkeypatch.undo()
            # 已经拥有的不再打断
            monkeypatch.setattr(tower, "roll_wild", lambda *a: config.monsters[rare])
            await pm.update_player("u", {"stamina": 100})
            await pm.heal_all_monsters("u")
            assert "遇到还没有的" not in await send("精灵爬塔 21 2")

        asyncio.run(scenario())


def test_other_commands_wait_while_auto_battle_runs(tmp_path):
    with game(tmp_path, NO_LOOT) as plugin:
        async def scenario():
            await register(plugin, level=40)
            pm, send = plugin.player_manager, solo(plugin)
            await pm.update_player("u", {"tower_floor": 5, "stamina": 100})
            task = asyncio.create_task(send("精灵爬塔 3 5"))
            while not plugin.battle_handlers.auto.is_busy("u"):
                await asyncio.sleep(0)
            for cmd in ("精灵退出", "精灵治疗", "精灵战斗", "精灵爬塔 3 5"):
                assert "自动战斗正在进行" in await send(cmd)
            assert "连打 5 场，胜 5 场" in await task
            assert (await pm.get_player("u"))["stamina"] >= 50
            assert "自动战斗正在进行" not in await send("精灵状态")

        asyncio.run(scenario())


def test_training_ground_types_rewards_and_loot(tmp_path, monkeypatch):
    with game(tmp_path, NO_LOOT) as plugin:
        from astrbot_plugin_spirit.core import tower
        from astrbot_plugin_spirit.handlers import auto_battle

        monkeypatch.setattr(auto_battle, "RARE_STARS", 9)  # 不因遇到稀有精灵而停下

        async def scenario():
            await register(plugin, level=40)
            pm, send, config = plugin.player_manager, solo(plugin), plugin.game_config
            for bad in ("精灵战斗 毒", "精灵战斗 11", "精灵战斗 火 很多"):
                assert "用法：精灵战斗" in await send(bad)
            for tid, t in config.types.items():
                await pm.update_player("u", {"stamina": 100})
                await send(f"精灵战斗 {t['name']}")
                foe = current(plugin).enemy_monster
                assert tid in foe["types"] and 37 <= foe["level"] <= 43
                await send("精灵退出")

            # 精灵经验 6 倍、金币 2 倍、训练师经验 4 倍，另有材料掉落
            monkeypatch.setattr(tower, "roll_training_loot", lambda c: [("精灵之尘", 2)])
            await pm.update_player("u", {"stamina": 100})
            before = await pm.get_player("u")
            dust = (await pm.get_inventory("u")).get("精灵之尘", 0)
            await send("精灵战斗")
            battle = current(plugin)
            level = battle.enemy_monster["level"]
            out = await send("精灵技能 自动")
            assert "战斗胜利" in out and "精灵之尘 x2" in out
            assert f"🎓{level * 20 * 4} 训练师经验" in out
            after = await pm.get_player("u")
            assert after["coins"] - before["coins"] == 2 * (20 + 4 * level)
            assert (await pm.get_inventory("u"))["精灵之尘"] == dust + 2

            await pm.update_player("u", {"stamina": 100})
            out = await send("精灵战斗 草 2")
            assert "训练场（🌿草）：连打 2 场" in out and "精灵之尘×4" in out

        asyncio.run(scenario())


def test_training_type_unavailable_at_low_level(tmp_path):
    with game(tmp_path) as plugin:
        from astrbot_plugin_spirit.core import tower

        async def scenario():
            await register(plugin, level=5)
            pm, send, config = plugin.player_manager, solo(plugin), plugin.game_config
            team = await pm.get_team("u")
            missing = [t for t in config.types if not tower.training_levels(config, team, t)]
            assert missing
            stamina = (await pm.get_player("u"))["stamina"]
            out = await send(f"精灵战斗 {config.types[missing[0]]['name']}")
            assert "遇不到" in out and f"Lv.{tower.type_levels(config, missing[0])[0]}~" in out
            assert (await pm.get_player("u"))["stamina"] == stamina
            assert tower.training_levels(config, team) == [2, 3, 4, 5]

        asyncio.run(scenario())


def test_tower_events_blessing_and_radar(tmp_path, monkeypatch):
    with game(tmp_path, {"debug": {"auto_win": True}}) as plugin:
        from astrbot_plugin_spirit.core import tower

        async def scenario():
            m = await register(plugin, level=30)
            pm, send = plugin.player_manager, solo(plugin)
            kind = ""
            monkeypatch.setattr(tower, "roll_event", lambda *a: kind)

            async def climb():
                await pm.update_player("u", {"stamina": 100})
                start = await send("精灵爬塔")
                return start, await send("精灵技能 1")

            async def set_hp(hp):
                data = (await pm.get_team("u"))[0]
                data["current_hp"] = hp
                await pm.update_monster_from_dict(m.instance_id, data)

            await set_hp(10)
            kind = "heal"
            _, out = await climb()
            team = (await pm.get_team("u"))[0]
            assert "治愈泉水" in out and team["current_hp"] >= 10 + int(m.max_hp * 0.3)
            kind = "trap"
            await set_hp(1)
            assert "陷阱" in (await climb())[1]
            assert (await pm.get_team("u"))[0]["current_hp"] >= 1

            # 力量祝福只在下一次爬塔生效一次，不叠加
            kind = "blessing"
            assert "获得力量祝福" in (await climb())[1]
            assert "力量祝福" in await send("精灵状态")
            kind = ""
            assert "力量祝福生效" in (await climb())[0]
            assert "力量祝福生效" not in (await climb())[0]

            # 宝箱入账；雷达保证稀有宝箱，用完为止
            kind = "chest"
            assert "发现宝箱" in (await climb())[1]
            kind = ""
            await pm.add_item("u", "探索雷达", 1)
            await send("精灵使用 探索雷达")
            diamonds = (await pm.get_player("u"))["diamonds"]
            found = ["稀有宝箱" in (await climb())[1] for _ in range(4)]
            assert found == [True, True, True, False] or (await pm.get_player("u"))["tower_floor"] >= 10
            assert found[:3] == [True] * 3 and (await pm.get_player("u"))["diamonds"] >= diamonds + 15

        asyncio.run(scenario())


def test_event_rates_and_trainer_level_rewards(tmp_path):
    with game(tmp_path) as plugin:
        from astrbot_plugin_spirit.core import tower

        random.seed(1)
        rolls = [tower.roll_event(40, 10, 20) for _ in range(20000)]
        share = {k: rolls.count(k) / len(rolls) for k in set(rolls)}
        assert share["chest"] == pytest.approx(0.4, abs=0.02) and share["rare_chest"] == pytest.approx(0.1, abs=0.01)
        assert share["heal"] + share["blessing"] + share["trap"] == pytest.approx(0.2, abs=0.02)
        assert all(tower.roll_event(0, 0, 0) == "" for _ in range(200))

        async def scenario():
            await register(plugin)
            pm = plugin.player_manager
            await pm.update_player("u", {"stamina": 10})
            result = await pm.add_exp("u", 1000 + 2000 + 5)
            assert result["new_level"] == 3 and "💎10" in result["text"]
            player = await pm.get_player("u")
            assert player["diamonds"] == 10 and player["stamina"] == 50 and player["exp"] == 5

        asyncio.run(scenario())


# ==================== 玩家切磋 ====================

async def start_match(plugin, send):
    await join(plugin, "a", "小明", [("烈焰龙", 80), ("水灵精", 10)])
    await join(plugin, "b", "小红", [("青叶狐", 5), ("岩石巨人", 30)])
    await send("a", "精灵切磋", mentions=("b",))
    return await send("b", "精灵切磋 接受")


def sender(plugin):
    async def send(uid, message, mentions=(), group="g1"):
        event = FakeEvent(uid, group_id=group, umo=f"test:group:{group}_{uid}", mentions=mentions)
        return flat(await send_text(plugin, event, message))

    return send


def test_pvp_invitation(tmp_path, monkeypatch):
    with game(tmp_path) as plugin:
        async def scenario():
            send = sender(plugin)
            await join(plugin, "a", "小明", [("烈焰龙", 20)])
            await join(plugin, "b", "小红", [("青叶狐", 20)])
            await join(plugin, "c", "小红", [])

            assert "切磋积分 1000" in await send("a", "精灵切磋")
            assert "不能和自己" in await send("a", "精灵切磋 小明")
            assert "没有找到" in await send("a", "精灵切磋 路人")
            assert "多位玩家" in await send("a", "精灵切磋 小红")
            assert "队伍为空" in await send("a", "精灵切磋", mentions=("c",))
            assert "还不是训练师" in await send("a", "精灵切磋", mentions=("zzz",))
            assert "没有等待你回应" in await send("b", "精灵切磋 接受")

            out = await send("a", "精灵切磋 @小红(123)", mentions=("999999", "b"))
            assert out.startswith("@b") and "小明 向 小红 发起切磋" in out
            assert "小明 正在邀请你" in await send("b", "精灵切磋")
            assert "请在收到邀请的群聊" in await send("b", "精灵切磋 接受", group="g2")
            assert "拒绝了" in await send("b", "精灵切磋 拒绝")

            # 邀请过期
            await send("a", "精灵切磋", mentions=("b",))
            plugin.pvp_handlers._invites["b"].created -= 999
            assert "没有等待你回应" in await send("b", "精灵切磋 接受")

            # 战斗中不能切磋
            await send("b", "精灵战斗")
            assert "正在战斗中" in await send("a", "精灵切磋", mentions=("b",))
            await send("b", "精灵退出")

            # 互相邀请直接开始
            await send("a", "精灵切磋", mentions=("b",))
            assert "切磋开始" in await send("b", "精灵切磋", mentions=("a",))

        asyncio.run(scenario())


def test_pvp_turns_and_settlement(tmp_path, monkeypatch):
    with game(tmp_path) as plugin:
        async def scenario():
            send, pm = sender(plugin), plugin.player_manager
            assert "切磋开始" in await start_match(plugin, send)
            match = plugin.pvp_handlers.get_match("a")
            assert match is plugin.pvp_handlers.get_match("b")
            battle = match.battle
            # 统一等级、满血、名字带主人
            assert {m["level"] for m in battle.player_team + battle.enemy_team} == {50}
            assert battle.player_monster["nickname"] == "小明的烈焰龙"

            # 切磋期间的限制
            assert "切磋中不能使用道具" in await send("a", "精灵道具")
            assert "切磋中不能捕捉" in await send("a", "精灵捕捉")
            assert "正在和玩家切磋" in await send("a", "精灵战斗")
            assert "正在和玩家切磋" in await send("a", "精灵爬塔")
            assert "战斗中不能" in await send("a", "精灵治疗")

            turn, _ = plugin.battle_system.next_pvp_actor(battle)
            first, second = ("a", "b") if turn else ("b", "a")
            assert "还没轮到你" in await send(second, "精灵技能 1")
            assert "所在的群聊" in await send(first, "精灵技能 1", group="g2")
            assert "切磋中不能自动战斗" in await send(first, "精灵技能 自动")
            assert "技能序号" in await send(first, "精灵技能 9")
            out = await send(first, "精灵技能 1")
            assert out.startswith(f"@{second}") and "使用了" in out
            assert "还没轮到你" in await send(first, "精灵技能 1")
            # 换宠占用一次行动，双方都行动后进入下一回合
            assert "第 2 回合" in await send(second, "精灵切换 2")

            # 倒下后必须先换替补，换上不占用行动
            foe = battle.enemy_monster
            foe["current_hp"] = 0
            assert "已经倒下" in await send("b", "精灵技能 1")
            assert "无效" in await send("b", "精灵切换 9")
            assert "去吧" in await send("b", "精灵切换 1" if battle.enemy_active_index else "精灵切换 2")

            # 打倒最后一只即获胜
            for m in battle.enemy_team:
                m["current_hp"] = 0
            battle.enemy_monster["current_hp"] = 1
            monkeypatch.setattr(random, "random", lambda: 0.5)
            battle.pvp_queue = [True, False]
            battle.player_monster["status"] = None
            out = await send("a", "精灵技能 1")
            assert "小明 获胜" in out and "1016（+16）" in out and "984（-16）" in out and "300 金币" in out
            a, b = await pm.get_player("a"), await pm.get_player("b")
            assert (a["pvp_score"], a["pvp_wins"], a["coins"]) == (1016, 1, 1300)
            assert (b["pvp_score"], b["pvp_losses"], b["coins"]) == (984, 1, 1100)
            assert plugin.pvp_handlers.get_match("a") is None is plugin.pvp_handlers.get_match("b")
            # 平时的精灵不受影响
            assert all(m["current_hp"] > 0 for m in await pm.get_monsters("b"))
            assert sorted(m["level"] for m in await pm.get_monsters("a")) == [10, 80]

            # 同一对手当天第二场为友谊赛
            await send("a", "精灵切磋", mentions=("b",))
            await send("b", "精灵切磋 接受")
            assert "认输" in (out := await send("a", "精灵退出")) and "第一回合就结束" in out
            await send("a", "精灵切磋", mentions=("b",))
            await send("b", "精灵切磋 接受")
            plugin.pvp_handlers.get_match("a").battle.turn_count = 5
            assert "友谊赛" in await send("a", "精灵退出")
            assert (await pm.get_player("a"))["pvp_score"] == 1016
            out = await send("a", "精灵排行 切磋")
            assert "切磋积分榜" in out and "1016 分" in out

        asyncio.run(scenario())


def test_pvp_timeout_and_stale(tmp_path):
    with game(tmp_path) as plugin:
        async def scenario():
            send = sender(plugin)
            await start_match(plugin, send)
            match = plugin.pvp_handlers.get_match("a")
            match.battle.turn_count = 3
            turn, _ = plugin.battle_system.next_pvp_actor(match.battle)
            idle, waiting = ("a", "b") if turn else ("b", "a")
            assert "可判其负" in await send(waiting, "精灵切磋")
            match.last_action -= 130
            assert "切磋进行中" in await send(idle, "精灵切磋")
            out = await send(waiting, "精灵切磋")
            assert "没有出手" in out and f"{match.name(not turn)} 获胜" in out

            # 双方都离开后自动作废；后台清理状态时一并结束
            await send("a", "精灵切磋", mentions=("b",))
            await send("b", "精灵切磋 接受")
            plugin.pvp_handlers.get_match("a").last_action -= 1000
            assert not plugin.battle_handlers.has_active_battle("b")
            await send("a", "精灵切磋", mentions=("b",))
            await send("b", "精灵切磋 接受")
            assert plugin.battle_handlers.clear_player_battles("a") == 1
            assert not plugin.battle_handlers.has_active_battle("b")

        asyncio.run(scenario())


def test_pvp_guard_lasts_until_next_enemy_action(tmp_path, monkeypatch):
    """轮流出手时，后手使用守护也能挡住对手的下一次攻击"""
    with game(tmp_path) as plugin:
        from astrbot_plugin_spirit.core.battle.models import ActionType, BattleAction

        system = plugin.battle_system
        monkeypatch.setattr(random, "random", lambda: 0.5)
        battle = system.create_pvp_battle(
            "a", [make(plugin, "烈焰龙", 50).to_dict()], [make(plugin, "岩石巨人", 50).to_dict()]
        )

        def act(is_player, skill):
            battle.pvp_queue = battle.pvp_queue or [True, False]
            assert battle.pvp_queue[0] is is_player
            return system.process_pvp_action(battle, BattleAction(ActionType.SKILL, "", skill_id=skill), is_player)

        act(True, "火球术")
        hp = battle.enemy_monster["current_hp"]
        act(False, "守护")
        assert "守护住了" in text(act(True, "火球术").messages) and battle.enemy_monster["current_hp"] == hp
        # 连续守护成功率减半
        assert battle.enemy_monster["_protect_streak"] == 1
        act(False, "守护")
        assert "守护住了" not in text(act(True, "火球术").messages)


@pytest.mark.parametrize("seed", range(6))
def test_pvp_random_play_always_finishes(tmp_path, seed):
    """随机出招直到结束：不会卡住，也不会出现轮到倒下的精灵出手"""
    with game(tmp_path) as plugin:
        async def scenario():
            rng = random.Random(seed)
            random.seed(seed)
            send = sender(plugin)
            names = list(plugin.game_config.monsters)
            for uid in ("a", "b"):
                await join(plugin, uid, uid, [(rng.choice(names), 40) for _ in range(rng.randint(1, 3))])
            await send("a", "精灵切磋", mentions=("b",))
            out = await send("b", "精灵切磋 接受")
            for _ in range(400):
                match = plugin.pvp_handlers.get_match("a")
                if not match:
                    break
                turn, must_switch = plugin.battle_system.next_pvp_actor(match.battle)
                team, active = match.side(turn)
                bench = [i + 1 for i, m in enumerate(team) if i != active and m["current_hp"] > 0]
                if must_switch or (bench and rng.random() < 0.15):
                    out = await send(match.user(turn), f"精灵切换 {rng.choice(bench)}")
                else:
                    out = await send(match.user(turn), f"精灵技能 {rng.randint(1, len(team[active]['skills']))}")
                assert "❌" not in out and "还没轮到" not in out, out
            assert "获胜" in out or "平局" in out

        asyncio.run(scenario())
