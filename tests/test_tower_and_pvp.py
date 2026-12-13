"""无尽塔与玩家切磋的规则测试。"""

import asyncio
import random

import pytest

from astrbot_stub import FakeEvent, send_text
from test_gameplay_rules import game, make, register, text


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

def test_tower_floors_are_fixed_and_get_harder(tmp_path):
    with game(tmp_path) as plugin:
        from astrbot_plugin_spirit.core import tower

        config = plugin.game_config
        for floor in (1, 10, 24, 37, 60):
            a, b = tower.build_floor(config, floor), tower.build_floor(config, floor)
            assert [(e["name"], e["stats"], e["skills"]) for e in a["enemies"]] == [
                (e["name"], e["stats"], e["skills"]) for e in b["enemies"]
            ]
            assert a["weather"] == b["weather"]
            assert all(1 <= len(e["skills"]) <= 4 for e in a["enemies"])
        assert [len(tower.build_floor(config, f)["enemies"]) for f in (1, 10, 11, 30, 31)] == [1, 1, 2, 1, 3]
        assert tower.build_floor(config, 10)["enemies"][0]["name"].startswith("守层者·")
        # 满级之后仍逐层变强
        assert tower.build_floor(config, 200)["level"] == 100
        strength = [
            sum(tower.build_floor(config, f)["enemies"][0]["stats"].values())
            / sum(config.get_item("monsters", tower.build_floor(config, f)["enemies"][0]["template_id"])["base_stats"].values())
            for f in (41, 61, 101)
        ]
        assert strength[0] < strength[1] < strength[2]
        for floor in range(1, 121):
            for item_id, _ in tower.floor_reward(config, floor)["items"]:
                assert config.get_item("items", item_id)


def test_tower_run(tmp_path):
    with game(tmp_path, {"debug": {"auto_win": True}}) as plugin:
        async def scenario():
            m = await register(plugin, level=30)
            pm = plugin.player_manager
            # 塔外已倒下也能满血进塔，且塔内不改动塔外血量
            data = (await pm.get_team("u"))[0]
            data["current_hp"] = 0
            await pm.update_monster_from_dict(m.instance_id, data)

            async def send(message):
                return text(await send_text(plugin, FakeEvent("u"), message))

            out = await send("精灵爬塔")
            assert "已通过 0 层" in out and "第 1 层" in out and "补给" not in out
            assert "用法" in await send("精灵爬塔 随便")
            before = await pm.get_player("u")
            out = await send("精灵爬塔 挑战")
            assert "挑战开始" in out and "第 1 层" in out and "精灵捕捉" not in out
            assert "未结束的战斗" in await send("精灵爬塔 挑战")
            await pm.add_item("u", "治疗药水", 1)
            assert "不能使用道具" in await send("精灵道具 治疗药水")
            assert "无法捕捉" in await send("精灵捕捉 精灵球")
            assert "战斗中不能" in await send("精灵治疗")

            out = await send("精灵技能 1")
            assert "通过第 1 层" in out
            after = await pm.get_player("u")
            assert after["tower_floor"] == 1 and after["coins"] == before["coins"] + 115
            assert after["stamina"] == before["stamina"] - 10
            team = await pm.get_team("u")
            assert team[0]["current_hp"] == 0 and (team[0]["exp"] > 0 or team[0]["level"] > 30)

            # 每日补给只领一次
            assert "今日补给" in await send("精灵爬塔")
            assert "今日补给" not in await send("精灵爬塔")

            # 守层者：一次多只由对手自动补位，奖励含钻石与道具
            await pm.update_player("u", {"tower_floor": 9, "stamina": 100})
            assert "守层者" in await send("精灵爬塔 挑战")
            assert "钻石" in await send("精灵技能 1")
            assert (await pm.get_inventory("u"))["魔力结晶"] == 5
            assert "对手剩余 2/2" in await send("精灵爬塔 挑战")
            assert "对手派出了" in await send("精灵技能 1")
            assert "通过第 11 层" in await send("精灵技能 1")

            # 放弃不掉层；进度已变动时不重复发奖
            await send("精灵爬塔 挑战")
            assert "已退出" in await send("精灵退出")
            assert (await pm.get_player("u"))["tower_floor"] == 11
            assert not await plugin.db.async_clear_tower_floor("u", 11)
            assert await plugin.db.async_get_game_state("u") == ("", {})

            out = await send("精灵排行 爬塔")
            assert "无尽塔排行榜" in out and "11 层" in out
            assert "无尽塔: 11 层" in await send("精灵状态")

            # 体力不足、探索中不能挑战
            await pm.update_player("u", {"stamina": 3})
            assert "体力不足" in await send("精灵爬塔 挑战")

        asyncio.run(scenario())


def test_tower_defeat_keeps_outside_state(tmp_path):
    with game(tmp_path) as plugin:
        async def scenario():
            await register(plugin, level=5)
            pm = plugin.player_manager
            await pm.update_player("u", {"tower_floor": 50})
            hp = (await pm.get_team("u"))[0]["current_hp"]
            await send_text(plugin, FakeEvent("u"), "精灵爬塔 挑战")
            out = ""
            for _ in range(20):
                out = text(await send_text(plugin, FakeEvent("u"), "精灵技能 1"))
                if "失败" in out:
                    break
            assert "最高层仍是第 50 层" in out
            player = await pm.get_player("u")
            assert player["tower_floor"] == 50 and player["losses"] == 0
            assert (await pm.get_team("u"))[0]["current_hp"] == hp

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
            assert "未结束的战斗" in await send("a", "精灵爬塔 挑战")
            assert "战斗中不能" in await send("a", "精灵治疗")

            turn, _ = plugin.battle_system.next_pvp_actor(battle)
            first, second = ("a", "b") if turn else ("b", "a")
            assert "还没轮到你" in await send(second, "精灵技能 1")
            assert "所在的群聊" in await send(first, "精灵技能 1", group="g2")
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


def test_pvp_timeout_stale_and_exploration(tmp_path):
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

            # 探索途中可以切磋，期间不能移动，「精灵退出」先认输而不离开地图
            await send("a", "精灵探索 新手森林")
            await send("a", "精灵切磋", mentions=("b",))
            await send("b", "精灵切磋 接受")
            event = FakeEvent("a", message_str="A2", group_id="g1", is_wake=True)
            assert "正在和玩家切磋" in flat([r async for r in plugin.cmd_move_coord(event)])
            assert "认输" in await send("a", "精灵退出")
            assert plugin.world_manager.get_active_map("a")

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
