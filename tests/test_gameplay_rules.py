"""战斗规则、成长、道具与「精灵详情」名称查询的回归测试。"""

from __future__ import annotations

import asyncio
import random
from contextlib import contextmanager
from datetime import datetime, timedelta

import pytest

from astrbot_stub import FakeEvent, load_plugin, run_cmd, send_text


@contextmanager
def game(tmp_path, config=None):
    plugin, _ = load_plugin(tmp_path, config or {})
    try:
        yield plugin
    finally:
        asyncio.run(plugin.terminate())


def make(plugin, name, level):
    from astrbot_plugin_spirit.core.monster import MonsterInstance

    return MonsterInstance.from_template(
        plugin.game_config.get_item("monsters", name),
        level=level, config_manager=plugin.game_config, nature_id="hardy",
        ivs={s: 15 for s in ("hp", "attack", "defense", "sp_attack", "sp_defense", "speed")},
    )


def wild(plugin, mine, enemy, level=30, extra=None):
    team = [make(plugin, mine, level).to_dict()]
    if extra:
        team.append(make(plugin, extra, level).to_dict())
    return plugin.battle_system.create_wild_battle("u", team, make(plugin, enemy, level).to_dict())


def cast(plugin, battle, skill, is_player=True):
    from astrbot_plugin_spirit.core.battle.models import ActionType, BattleAction

    return plugin.battle_system._execute_skill(battle, BattleAction(ActionType.SKILL, "", skill_id=skill), is_player)


async def register(plugin, uid="u", name="烈焰龙", level=20):
    await plugin.player_manager.create_player(uid, "测试")
    m = make(plugin, name, level)
    await plugin.player_manager.add_monster(uid, m)
    await plugin.player_manager.set_team(uid, [m.instance_id])
    return m


def text(out):
    return "\n".join(map(str, out))


# ==================== 技能效果 ====================

def test_self_buffs_and_debuffs_hit_the_right_side(tmp_path):
    with game(tmp_path) as plugin:
        calc = plugin.battle_system.damage_calculator
        for skill, stat in (("剑舞", "attack"), ("铁壁", "defense"), ("高速移动", "speed"), ("光之壁", "sp_defense")):
            battle = wild(plugin, "岩石巨人", "水灵精")
            mine, foe = (calc.get_effective_stat(battle, side, stat) for side in (True, False))
            cast(plugin, battle, skill)
            assert calc.get_effective_stat(battle, True, stat) == int(mine * 1.4)
            assert calc.get_effective_stat(battle, False, stat) == foe

        battle = wild(plugin, "岩石巨人", "海皇龙")
        foe_speed = calc.get_effective_stat(battle, False, "speed")
        while not battle.enemy_monster.get("_debuff_speed"):
            cast(plugin, battle, "岩石封锁")
        assert calc.get_effective_stat(battle, False, "speed") == int(foe_speed * 0.8)

        # 叠加有上限，到期后恢复
        for _ in range(9):
            cast(plugin, battle, "剑舞")
        assert battle.player_monster["_buff_attack"] == 100
        for _ in range(4):
            plugin.battle_system.status_handler.apply_regen_effects(battle)
        assert not battle.player_monster["_buff_attack"]


def test_status_and_special_effects_work(tmp_path, monkeypatch):
    with game(tmp_path) as plugin:
        battle = wild(plugin, "雷电鼠", "水灵精")
        while battle.enemy_monster.get("status") != "paralyze":
            cast(plugin, battle, "电磁波")

        battle = wild(plugin, "花蕾鹿", "水灵精")
        while not battle.enemy_monster.get("_leech_seed"):
            cast(plugin, battle, "寄生种子")
        cast(plugin, battle, "噩梦")
        battle.player_monster["current_hp"] = 1
        foe = battle.enemy_monster
        plugin.battle_system.status_handler.apply_lingering_damage(battle)
        assert foe["current_hp"] == foe["max_hp"] - 2 * (foe["max_hp"] // 16)
        assert battle.player_monster["current_hp"] == 1 + foe["max_hp"] // 16

        # 守护挡住对手技能，对手的自我强化不受影响
        battle = wild(plugin, "雪绒兔", "烈焰龙")
        cast(plugin, battle, "守护")
        full = battle.player_monster["current_hp"]
        assert "守护住了" in text(cast(plugin, battle, "喷射火焰", is_player=False)["messages"])
        assert battle.player_monster["current_hp"] == full
        cast(plugin, battle, "剑舞", is_player=False)
        assert battle.enemy_monster["_buff_attack"] == 40
        plugin.battle_system.status_handler.apply_lingering_damage(battle)
        cast(plugin, battle, "喷射火焰", is_player=False)
        assert battle.player_monster["current_hp"] < full

        # 反伤
        battle = wild(plugin, "火焰猫", "岩石巨人")
        result = {"damage": 0}
        while not result["damage"]:
            result = cast(plugin, battle, "烈火冲撞")
        lost = battle.player_monster["max_hp"] - battle.player_monster["current_hp"]
        assert lost == max(1, int(result["damage"] * 0.25))

        # 飞叶快刀走高暴击率
        monkeypatch.setattr(random, "random", lambda: 0.2)
        skills = plugin.game_config.skills
        assert plugin.battle_system.damage_calculator._check_critical(skills["飞叶快刀"], {})
        assert not plugin.battle_system.damage_calculator._check_critical(skills["藤鞭"], {})


# ==================== 倒下与换人 ====================

def test_fainted_monster_cannot_act_and_is_replaced_for_free(tmp_path):
    from_models = __import__("astrbot_plugin_spirit.core.battle.models", fromlist=["x"])
    with game(tmp_path) as plugin:
        async def scenario():
            await register(plugin, level=30)
            second = make(plugin, "水灵精", 30)
            await plugin.player_manager.add_monster("u", second)
            await plugin.player_manager.add_to_team("u", second.instance_id)
            await run_cmd(plugin.cmd_battle(FakeEvent("u")))
            battle = plugin.battle_handlers.get_active_battle("test:group:1001", "u")
            battle.player_monster["current_hp"] = 0
            foe_hp = battle.enemy_monster["current_hp"]

            for gen in (plugin.cmd_battle_skill(FakeEvent("u"), 1), plugin.cmd_battle_catch(FakeEvent("u"), "")):
                assert "已经倒下" in text(await run_cmd(gen))
            assert battle.enemy_monster["current_hp"] == foe_hp

            # 补位不挨打
            hp = battle.player_team[1]["current_hp"]
            await run_cmd(plugin.cmd_battle_switch(FakeEvent("u"), 2))
            assert battle.player_active_index == 1 and battle.player_team[1]["current_hp"] == hp

            # 战斗中不能做会被战斗结果覆盖的操作
            assert "战斗中不能" in text(await run_cmd(plugin.cmd_heal(FakeEvent("u"))))
            assert "战斗中不能" in text(await run_cmd(plugin.cmd_withdraw(FakeEvent("u"), 1)))
            await plugin.player_manager.add_item("u", "经验糖果S", 1)
            assert "战斗中不能" in text(await run_cmd(plugin.cmd_use_item(FakeEvent("u"), "经验糖果S", 1)))
            assert await plugin.player_manager.has_item("u", "经验糖果S")

        asyncio.run(scenario())

        # 同回合内被先手击倒的一方不再出招
        battle = wild(plugin, "水灵精", "炎魔龙", extra="水灵精")
        battle.player_monster["current_hp"] = 1
        battle.enemy_monster["skills"] = ["地震"]
        full = battle.enemy_monster["current_hp"]
        asyncio.run(plugin.battle_system.process_turn(
            battle, from_models.BattleAction(from_models.ActionType.SKILL, "", skill_id="水枪")
        ))
        assert battle.player_monster["current_hp"] == 0 and battle.enemy_monster["current_hp"] == full


def test_battle_temps_are_not_saved(tmp_path):
    with game(tmp_path) as plugin:
        async def scenario():
            m = await register(plugin)
            data = (await plugin.player_manager.get_team("u"))[0]
            data.update({"_buff_attack": 100, "_shield": 50, "current_hp": 7})
            await plugin.player_manager.update_monster_from_dict(m.instance_id, data)
            saved = (await plugin.player_manager.get_team("u"))[0]
            assert saved["current_hp"] == 7 and "_buff_attack" not in saved and "_shield" not in saved

        asyncio.run(scenario())


# ==================== 成长 ====================

def test_evolution_works_for_new_and_existing_monsters(tmp_path):
    with game(tmp_path) as plugin:
        async def scenario():
            m = await register(plugin, level=29)
            # 模拟修复前存档：进化信息为空
            old = m.to_dict()
            old.update({"evolves_to": None, "evolution_level": None})
            await plugin.player_manager.update_monster_from_dict(m.instance_id, old)
            assert "没有可进化" in text(await run_cmd(plugin.cmd_evolve(FakeEvent("u"))))

            await plugin.player_manager.add_item("u", "经验糖果XL", 1)
            out = text(await run_cmd(plugin.cmd_use_item(FakeEvent("u"), "经验糖果XL", 1)))
            assert "可以进化了" in out
            assert "炎魔龙" in text(await run_cmd(plugin.cmd_evolve(FakeEvent("u"), 1)))
            evolved = (await plugin.player_manager.get_monsters("u"))[0]
            assert evolved["template_id"] == "炎魔龙" and evolved["evolves_from"] == "烈焰龙"
            assert evolved["evolves_to"] is None

        asyncio.run(scenario())


def test_every_evolution_and_reference_in_default_data_is_valid(tmp_path):
    with game(tmp_path) as plugin:
        cfg = plugin.game_config
        for name, m in cfg.monsters.items():
            for skill in [*m["skills"], *(m.get("learnable_skills") or {}).values()]:
                assert skill in cfg.skills, (name, skill)
            if m.get("evolution"):
                assert make(plugin, name, 100).evolve(cfg) is not None
        for boss in cfg.bosses.values():
            assert all(s in cfg.skills for s in boss["skills"])
            assert all(d["item_id"] in cfg.items for d in boss["rewards"]["drops"])


def test_boss_first_clear_rewards_and_drops(tmp_path):
    with game(tmp_path, {"debug": {"auto_win": True}}) as plugin:
        async def scenario():
            await register(plugin)
            boss = plugin.game_config.bosses["森林守护者"]
            coins = []
            for _ in range(2):
                before = await plugin.player_manager.get_player("u")
                await run_cmd(plugin.cmd_explore(FakeEvent("u"), "新手森林"))
                await plugin.db.async_set_game_state("u", "battling", {
                    "is_boss": True, "boss_id": "森林守护者", "from_explore": True, "region_id": "新手森林",
                })
                await run_cmd(plugin.battle_handlers.start_battle_from_state(FakeEvent("u"), "u"))
                await run_cmd(plugin.cmd_battle_skill(FakeEvent("u"), 1))
                after = await plugin.player_manager.get_player("u")
                coins.append(after["coins"] - before["coins"])
                plugin.world_manager.clear_active_map("u")
            assert coins[0] - coins[1] == boss["rewards"]["coins"]
            assert after["diamonds"] == boss["rewards"]["diamonds"]
            # 掉落每天只结算一次，首次战胜首领另得精英挑战礼包
            inv = await plugin.player_manager.get_inventory("u")
            assert inv["精灵球"] == 2 and inv["精英挑战礼包"] == 1

        asyncio.run(scenario())


# ==================== 体力 ====================

def test_full_stamina_does_not_bank_recovery(tmp_path):
    with game(tmp_path) as plugin:
        async def scenario():
            await register(plugin)
            pm = plugin.player_manager
            long_ago = (datetime.now() - timedelta(hours=10)).strftime("%Y-%m-%d %H:%M:%S")
            await pm.update_player("u", {"last_stamina_update": long_ago})
            assert await pm.consume_stamina("u", 60)
            assert (await pm.get_player("u"))["stamina"] == 40

            # 12 分钟恢复 2 点，并保留 2 分钟零头
            ts = (datetime.now() - timedelta(minutes=12)).strftime("%Y-%m-%d %H:%M:%S")
            await pm.update_player("u", {"last_stamina_update": ts})
            player = await pm.get_player("u")
            assert player["stamina"] == 42
            left = datetime.now() - datetime.strptime(player["last_stamina_update"], "%Y-%m-%d %H:%M:%S")
            assert timedelta(minutes=1) < left < timedelta(minutes=3)

        asyncio.run(scenario())


# ==================== 道具 ====================

def test_medicine_revive_and_status(tmp_path):
    with game(tmp_path) as plugin:
        async def scenario():
            m = await register(plugin)
            pm = plugin.player_manager
            for item in ("解毒剂", "麻痹治愈", "治疗药水", "复活药"):
                await pm.add_item("u", item, 5)

            async def patch(**kw):
                data = (await pm.get_team("u"))[0]
                data.update(kw)
                await pm.update_monster_from_dict(m.instance_id, data)

            async def use(name):
                return text(await run_cmd(plugin.cmd_use_item(FakeEvent("u"), name, 1)))

            async def current():
                return (await pm.get_team("u"))[0]

            # 满血也能解状态，且不回血；药不对症不消耗
            await patch(status="poison", current_hp=m.max_hp)
            assert "没有" in await use("麻痹治愈")
            assert "状态解除" in await use("解毒剂")
            assert (await current())["status"] is None
            inv = await pm.get_inventory("u")
            assert inv["麻痹治愈"] == 5 and inv["解毒剂"] == 4

            # 倒下的精灵不能靠药水站起来，只能复活；复活后状态为空
            await patch(current_hp=0)
            assert "已经倒下" in await use("治疗药水")
            assert "复活" in await use("复活药")
            assert (await current())["status"] is None and (await current())["current_hp"] > 0

        asyncio.run(scenario())


def test_gifts_card_exchange_and_radar(tmp_path):
    with game(tmp_path) as plugin:
        async def scenario():
            await register(plugin)
            pm = plugin.player_manager
            for item, n in (("豪华补给箱", 1), ("钻石月卡", 2), ("神秘碎片", 19), ("探索雷达", 1), ("传送石", 1)):
                await pm.add_item("u", item, n)

            async def use(name):
                return text(await run_cmd(plugin.cmd_use_item(FakeEvent("u"), name, 1)))

            before = (await pm.get_player("u"))["coins"]
            await use("豪华补给箱")
            inv = await pm.get_inventory("u")
            assert inv["高级精灵球"] == 20 and inv["经验糖果L"] == 5
            assert (await pm.get_player("u"))["coins"] == before + 10000

            # 月卡：签到发放，重复购买顺延
            await use("钻石月卡")
            assert "月卡钻石 +30" in text(await run_cmd(plugin.cmd_sign(FakeEvent("u"))))
            assert (await pm.get_player("u"))["diamonds"] == 30
            await use("钻石月卡")
            last = (await pm.get_monthly_card("u"))["expires_at"][:10]
            assert last == (datetime.now() + timedelta(days=59)).strftime("%Y-%m-%d")
            assert (await pm.get_player("u"))["diamonds"] == 30

            assert "兑换到" in await use("神秘碎片")
            assert "兑换需要 10 个" in await use("神秘碎片")
            assert (await pm.get_inventory("u"))["神秘碎片"] == 9

            assert "只能在探索地图时使用" in await use("探索雷达")
            await run_cmd(plugin.cmd_explore(FakeEvent("u"), "新手森林"))
            await use("探索雷达")
            assert all(c.is_visible or c.is_explored for c in pm_map(plugin).cells.values())
            exp_map = pm_map(plugin)
            exp_map.player_x = exp_map.player_y = 0
            assert "传送到了首领身旁" in await use("传送石")
            boss = next(c for c in exp_map.cells.values() if c.boss_id)
            assert abs(boss.x - exp_map.player_x) + abs(boss.y - exp_map.player_y) == 1
            inv = await pm.get_inventory("u")
            assert "探索雷达" not in inv and "传送石" not in inv

        def pm_map(p):
            return p.world_manager.get_active_map("u")

        asyncio.run(scenario())


def test_battle_boosters_and_special_balls(tmp_path):
    with game(tmp_path) as plugin:
        async def scenario():
            await register(plugin, level=30)
            pm = plugin.player_manager
            await pm.add_item("u", "攻击强化剂", 1)
            await pm.add_item("u", "治疗药水", 1)
            await run_cmd(plugin.cmd_battle(FakeEvent("u")))
            battle = plugin.battle_handlers.get_active_battle("test:group:1001", "u")
            battle.enemy_monster["skills"] = ["高速移动"]
            calc = plugin.battle_system.damage_calculator
            base = calc.get_effective_stat(battle, True, "sp_attack")
            assert "攻击强化剂" in text(await run_cmd(plugin.cmd_battle_item(FakeEvent("u"))))
            await run_cmd(plugin.cmd_battle_item(FakeEvent("u"), "攻击强化剂"))
            assert calc.get_effective_stat(battle, True, "sp_attack") == int(base * 1.3)
            # 满血喝药不消耗
            assert "HP已满" in text(await run_cmd(plugin.cmd_battle_item(FakeEvent("u"), "治疗药水")))
            assert await pm.has_item("u", "治疗药水")

        asyncio.run(scenario())

        rate = plugin.battle_system.get_ball_rate
        battle = wild(plugin, "烈焰龙", "光明鸟", level=40)
        assert rate(battle, "速度球") == 2.5
        battle.turn_count = 4
        assert rate(battle, "速度球") == 1.0
        assert rate(battle, "重量球") == 3.0 and rate(battle, "神圣精灵球") == 6.0
        assert rate(wild(plugin, "烈焰龙", "水灵精", level=10), "重量球") == 1.5


def test_stronger_buff_is_not_overwritten(tmp_path):
    with game(tmp_path) as plugin:
        async def scenario():
            await register(plugin)
            pm = plugin.player_manager
            await pm.add_item("u", "双倍经验卡", 1)
            await pm.add_item("u", "经验护符", 1)
            await run_cmd(plugin.cmd_use_item(FakeEvent("u"), "双倍经验卡", 1))
            assert "未消耗" in text(await run_cmd(plugin.cmd_use_item(FakeEvent("u"), "经验护符", 1)))
            assert await pm.has_item("u", "经验护符")
            assert await pm.get_buff_multiplier("u", "exp_rate") == 2.0

        asyncio.run(scenario())


# ==================== 探索 ====================

def test_explore_events_and_all_fainted_guard(tmp_path):
    from_world = __import__("astrbot_plugin_spirit.core.world", fromlist=["x"])
    with game(tmp_path) as plugin:
        async def scenario():
            m = await register(plugin)
            pm = plugin.player_manager
            await run_cmd(plugin.cmd_explore(FakeEvent("u"), "新手森林"))
            exp_map = plugin.world_manager.get_active_map("u")
            exp_map.player_x = exp_map.player_y = 0

            def place(event_type, data):
                cell = exp_map.get_cell(1, 0)
                cell.cell_type, cell.event_type, cell.event_data = from_world.CellType.EVENT, event_type, data
                exp_map.player_x = exp_map.player_y = 0

            async def step():
                return text(await run_cmd(plugin.cmd_move_coord(FakeEvent("u", "B1", is_wake=True))))

            data = (await pm.get_team("u"))[0]
            data["current_hp"] = 1
            await pm.update_monster_from_dict(m.instance_id, data)
            place(from_world.EventType.HEAL, {"heal_percent": 30})
            await step()
            assert (await pm.get_team("u"))[0]["current_hp"] == 1 + int(m.max_hp * 0.3)

            place(from_world.EventType.BUFF, {"percent": 20, "turns": 5})
            await step()
            await plugin.db.async_set_game_state("u", "battling", {
                "monster_data": make(plugin, "水灵精", 5).to_dict(), "from_explore": True,
            })
            out = await run_cmd(plugin.battle_handlers.start_battle_from_state(FakeEvent("u"), "u"))
            assert "力量祝福生效" in text(out) and not exp_map.next_battle_buff
            await run_cmd(plugin.cmd_exit(FakeEvent("u")))

            data["current_hp"] = 0
            await pm.update_monster_from_dict(m.instance_id, data)
            place(from_world.EventType.STORY, {})
            assert "没有可战斗的精灵" in await step()
            assert (exp_map.player_x, exp_map.player_y) == (0, 0)

        asyncio.run(scenario())


def test_switching_region_settles_old_map(tmp_path):
    with game(tmp_path) as plugin:
        async def scenario():
            await register(plugin)
            await run_cmd(plugin.cmd_explore(FakeEvent("u"), "新手森林"))
            before = (await plugin.player_manager.get_player("u"))["coins"]
            out = text(await run_cmd(plugin.cmd_explore(FakeEvent("u"), "新手森林")))
            assert "探索完成" in out
            assert (await plugin.player_manager.get_player("u"))["coins"] >= before + 40

        asyncio.run(scenario())


# ==================== 精灵详情 ====================

@pytest.mark.parametrize("query, expected", [
    ("烈焰龙", ["📖 烈焰龙", "【图鉴资料】", "Lv.30 → 炎魔龙", "烈焰火山", "弱点 水×2"]),
    ("炎魔龙", ["由 烈焰龙 进化而来"]),
    ("全满药水", ["道具 · 全满药水", "售价：💰500", "当前持有：2 个", "精灵道具 全满药水"]),
    ("暗影球", ["道具 · 暗影球", "技能 · 暗影球"]),
    ("剑舞", ["自身攻击提升 40%，持续 3 回合", "可习得精灵"]),
    ("混沌之主", ["首领 · 混沌之主 Lv.80", "混沌裂隙", "💎200", "混沌宝珠×1(10%)"]),
    ("药水", ["找到", "全满药水（道具）"]),
    ("超级球", ["没有找到"]),
    ("炎魔", ["找到 2 个", "炎魔龙（精灵）", "地狱炎魔（首领）"]),
])
def test_detail_by_name(tmp_path, query, expected):
    with game(tmp_path) as plugin:
        async def scenario():
            await register(plugin)
            await plugin.player_manager.add_item("u", "全满药水", 2)
            return text(await run_cmd(plugin.cmd_detail(FakeEvent("u"), query)))

        out = asyncio.run(scenario())
        for part in expected:
            assert part in out, out


def test_detail_by_index_nickname_and_without_account(tmp_path):
    with game(tmp_path) as plugin:
        async def scenario():
            await register(plugin)
            await run_cmd(plugin.cmd_rename(FakeEvent("u"), "1 小火龙"))
            for query in ("1", "小火龙"):
                out = text(await run_cmd(plugin.cmd_detail(FakeEvent("u"), query)))
                assert "个体值" in out and "进化：Lv.30 → 炎魔龙" in out
            assert "1 到 1" in text(await run_cmd(plugin.cmd_detail(FakeEvent("u"), "9")))
            # 未注册也能查图鉴
            other = text(await run_cmd(plugin.cmd_detail(FakeEvent("x"), "烈焰龙")))
            assert "还没有「烈焰龙」" in other and "【图鉴资料】" in other and "【我的精灵】" not in other
            assert "还没有精灵" in text(await run_cmd(plugin.cmd_detail(FakeEvent("x"), "")))

            # 所有资料都能正常渲染
            for kind in ("monsters", "items", "skills", "bosses"):
                for name in plugin.game_config.get(kind):
                    assert "没有找到" not in plugin.monster_handlers.encyclopedia.describe(name, {})

        asyncio.run(scenario())


def test_detail_is_identical_for_index_name_and_nickname(tmp_path):
    with game(tmp_path) as plugin:
        async def scenario():
            await register(plugin)
            pm = plugin.player_manager
            await pm.add_monster("u", make(plugin, "水灵精", 12))
            await run_cmd(plugin.cmd_rename(FakeEvent("u"), "2 小水"))

            async def detail(query):
                return text(await run_cmd(plugin.cmd_detail(FakeEvent("u"), query)))

            assert await detail("1") == await detail("烈焰龙")
            assert await detail("2") == await detail("水灵精") == await detail("小水")
            out = await detail("水灵精")
            for part in ("【我的精灵】「小水」序号 2 | Lv.12", "个体值", "技能：", "【图鉴资料】", "出没区域", "种族值"):
                assert part in out

            # 同种多只：默认取出战中的，并提示其余序号
            await pm.add_monster("u", make(plugin, "烈焰龙", 50))
            out = await detail("烈焰龙")
            assert "序号 1 | Lv.20 | 出战中" in out and "还有同种精灵，序号 3" in out
            assert "Lv.50" in await detail("3")

        asyncio.run(scenario())


def test_long_output_is_forwarded_but_battle_panel_is_not(tmp_path):
    from astrbot_stub import FakeNodes

    with game(tmp_path) as plugin:
        async def scenario():
            await register(plugin)

            def forwarded(out):
                return isinstance(out[0], list) and isinstance(out[0][0], FakeNodes)

            def qq():
                return FakeEvent("u", platform_name="aiocqhttp")

            assert forwarded(await run_cmd(plugin.cmd_detail(qq(), "1")))
            assert forwarded(await run_cmd(plugin.cmd_detail(qq(), "混沌之主")))
            assert forwarded(await run_cmd(plugin.cmd_shop(qq())))
            assert forwarded(await run_cmd(plugin.cmd_regions(qq())))
            assert not forwarded(await run_cmd(plugin.cmd_detail(qq(), "精灵球")))
            out = await run_cmd(plugin.cmd_battle(qq()))
            assert "战斗开始" in text(out) and not forwarded(out)

        asyncio.run(scenario())


# ==================== 规则调整 ====================

def test_every_item_has_a_use_and_a_source(tmp_path):
    with game(tmp_path) as plugin:
        items = plugin.game_config.items
        wiki = plugin.monster_handlers.encyclopedia
        dropped = {d["item_id"] for b in plugin.game_config.bosses.values() for d in b["rewards"]["drops"]}
        other = {
            "每日签到宝箱", "新手大礼包", "精英挑战礼包", "春节福袋",  # 签到、注册、首领、节日
            "远古符文", "钻石礼包小", "幸运四叶草",  # 稀有宝箱
        }
        for name, item in items.items():
            assert wiki._usage(item), f"{name} 没有用途"
            assert item["shop_available"] or name in dropped | other, f"{name} 没有来源"
            assert not (item["shop_available"] and item["price"] <= 0), name
            # 不能低买高卖，也不能用金币买到钻石
            if item["sellable"] and item["shop_available"] and item["currency"] == "coins":
                assert item["sell_price"] < item["price"], name
            if item["shop_available"] and item["currency"] == "coins":
                assert "diamonds_max" not in item["effect"], name
        assert "体力药水" in items and "大体力药水" in items
        assert not any("VIP" in i["name"] or "小体力" in i["name"] for i in items.values())


def test_stamina_potions_daily_limit_and_temporary_cap(tmp_path):
    with game(tmp_path) as plugin:
        async def scenario():
            await register(plugin)
            pm = plugin.player_manager
            await pm.add_item("u", "体力药水", 5)
            await pm.add_item("u", "大体力药水", 2)

            async def use(name):
                return text(await run_cmd(plugin.cmd_use_item(FakeEvent("u"), name)))

            await pm.consume_stamina("u", 90)
            assert "当前: 40/100" in await use("体力药水")
            assert "当前: 120/120" in await use("大体力药水")
            await use("大体力药水")  # 生效期间只顺延时间
            player = await pm.get_player("u")
            assert player["max_stamina"] == 120 and "体力上限 +20" in await pm.get_player_info_text("u")
            await pm.consume_stamina("u", 50)
            assert "今天已经用过 3 瓶" in await use("体力药水")
            assert (await pm.get_inventory("u"))["体力药水"] == 4

            # 到期后上限收回，只扣一次
            buffs = await pm.get_active_buffs("u")
            buffs["stamina_cap"]["expires_at"] = "2020-01-01 00:00:00"
            await pm._save_buffs("u", buffs)
            await asyncio.gather(*(pm.get_player("u") for _ in range(5)))
            player = await pm.get_player("u")
            assert player["max_stamina"] == 100 and player["stamina"] <= 100

        asyncio.run(scenario())


def test_growth_items(tmp_path):
    with game(tmp_path) as plugin:
        async def scenario():
            m = await register(plugin, level=19)
            pm = plugin.player_manager
            for item, n in (("火之石", 1), ("水之石", 1), ("龙之鳞片", 1), ("世界树之叶", 1), ("精灵之尘", 40),
                            ("魔力结晶", 100), ("远古符文", 1), ("星辰之沙", 5), ("经验糖果M", 20)):
                await pm.add_item("u", item, n)

            async def use(name, extra=""):
                return text(await run_cmd(plugin.cmd_use_item(FakeEvent("u"), name, 1, extra)))

            async def mine():
                return (await pm.get_monsters("u"))[0]

            # 进化石：属性相符且最多提前 10 级
            assert "不符" in await use("水之石")
            assert "需要达到 Lv.20" in await use("火之石")
            await pm.add_item("u", "经验糖果L", 2)
            await use("经验糖果L")
            await use("经验糖果L")
            assert 20 <= (await mine())["level"] < 30
            assert "进化成了 炎魔龙" in await use("火之石")
            assert (await mine())["template_id"] == "炎魔龙"
            assert "没有后续进化" in await use("水之石")
            assert (await pm.get_inventory("u"))["水之石"] == 1

            # 特训
            assert "用法" in await use("精灵之尘")
            before = (await mine())["stats"]["sp_attack"]
            assert "完成特训" in await use("精灵之尘", "特攻")
            assert (await mine())["evs"]["sp_attack"] == 20 and (await mine())["stats"]["sp_attack"] > before
            assert (await pm.get_inventory("u"))["精灵之尘"] == 20

            # 装备与强化：换装退回旧装备，强化等级保留
            assert "还没有携带装备" in await use("魔力结晶")
            assert "防御、特防 +10%" in await use("龙之鳞片")
            for _ in range(5):
                await use("魔力结晶")
            assert "最高 5 级" in await use("魔力结晶")
            assert (await pm.get_inventory("u"))["魔力结晶"] == 25
            assert "龙之鳞片 已放回背包" in await use("世界树之叶")
            data = await mine()
            assert data["held_item"] == "世界树之叶" and data["equip_level"] == 5

            nature = data["nature_id"]
            await use("远古符文")
            assert (await mine())["nature_id"] != nature
            assert "兑换到" in await use("星辰之沙")

            # 放生时装备退回背包
            await pm.add_monster("u", make(plugin, "水灵精", 5))
            await run_cmd(plugin.cmd_deploy(FakeEvent("u"), 2))
            await run_cmd(plugin.cmd_withdraw(FakeEvent("u"), 1))
            mons = await pm.get_monsters("u")
            idx = next(i for i, x in enumerate(mons, 1) if x["instance_id"] == m.instance_id)
            owned = (await pm.get_inventory("u")).get("世界树之叶", 0)  # 随机兑换可能也得到它
            await run_cmd(plugin.cmd_release(FakeEvent("u"), idx))
            assert (await pm.get_inventory("u"))["世界树之叶"] == owned + 1

        asyncio.run(scenario())


def test_held_item_effects_in_battle(tmp_path, monkeypatch):
    with game(tmp_path) as plugin:
        calc = plugin.battle_system.damage_calculator

        def battle_with(item, level=0, enemy="水灵精"):
            mine = make(plugin, "烈焰龙", 30).to_dict()
            mine.update(held_item=item, equip_level=level)
            return plugin.battle_system.create_wild_battle("u", [mine], make(plugin, enemy, 30).to_dict())

        base = calc.get_effective_stat(battle_with(None), True, "defense")
        assert calc.get_effective_stat(battle_with("龙之鳞片"), True, "defense") == int(base * 1.1)
        assert calc.get_effective_stat(battle_with("龙之鳞片", 5), True, "defense") == int(base * 1.2)

        battle = battle_with("世界树之叶")
        battle.player_monster["current_hp"] = 10
        plugin.battle_system.status_handler.apply_regen_effects(battle)
        assert battle.player_monster["current_hp"] == 10 + max(1, int(battle.player_monster["max_hp"] * 0.03))

        monkeypatch.setattr(random, "random", lambda: 0.0)
        battle = battle_with("凤凰羽毛")
        battle.player_monster["current_hp"] = 0
        from astrbot_plugin_spirit.core.battle.models import TurnResult

        assert not plugin.battle_system._check_battle_end(battle, TurnResult(1))
        assert battle.player_monster["current_hp"] > 0
        battle.player_monster["current_hp"] = 0  # 每场只复活一次
        assert plugin.battle_system._check_battle_end(battle, TurnResult(1))

        battle = battle_with("时空碎片")
        assert "行动失败" in text(cast(plugin, battle, "水枪", is_player=False)["messages"])
        assert "追加" in text(cast(plugin, battle_with("雷神之锤碎片", enemy="岩石巨人"), "烈焰爪")["messages"])


def test_learn_and_replace_skills(tmp_path):
    with game(tmp_path) as plugin:
        async def scenario():
            m = make(plugin, "烈焰龙", 30)
            m.skills.append("喷射火焰")
            pm = plugin.player_manager
            await pm.create_player("u", "测试")
            await pm.add_monster("u", m)
            await pm.set_team("u", [m.instance_id])

            async def learn(*args):
                return text(await run_cmd(plugin.cmd_learn(FakeEvent("u"), *args)))

            assert "剑舞" in await learn(1)
            assert "指定要替换的位置" in await learn(1, "剑舞")
            coins = (await pm.get_player("u"))["coins"]
            assert "学会了 剑舞" in await learn(1, "剑舞", 2)
            data = (await pm.get_monsters("u"))[0]
            assert data["skills"] == ["火球术", "剑舞", "火焰吐息", "喷射火焰"]
            assert (await pm.get_player("u"))["coins"] == coins - 300
            # 忘掉的可以学回来，进化后也能学到新形态与旧形态的技能
            assert "烈焰爪" in await learn(1)
            await run_cmd(plugin.cmd_evolve(FakeEvent("u"), 1))
            out = await learn(1)
            assert "地震" in out and "烈焰爪" in out
            assert "不能学习" in await learn(1, "冲浪", 1)

        asyncio.run(scenario())


def test_failed_catch_lets_enemy_act_and_master_ball_is_strong(tmp_path, monkeypatch):
    models = __import__("astrbot_plugin_spirit.core.battle.models", fromlist=["x"])
    with game(tmp_path) as plugin:
        battle = wild(plugin, "水灵精", "光明鸟")
        battle.enemy_monster["skills"] = ["圣光术"]
        battle.enemy_monster["current_hp"] = battle.enemy_monster["max_hp"] // 5
        assert plugin.battle_system.get_catch_chance(battle, "大师球") == 0.95
        assert plugin.battle_system.get_catch_chance(battle, "高级精灵球") < 0.2

        plugin.battle_system.player_manager = None
        monkeypatch.setattr(random, "random", lambda: 0.99)
        hp = battle.player_monster["current_hp"]
        catch = models.BattleAction(models.ActionType.CATCH, "", ball_id="精灵球")
        result = asyncio.run(plugin.battle_system.process_turn(battle, catch))
        assert "捕捉失败" in text(result.messages) and battle.player_monster["current_hp"] < hp


def test_weather_effects(tmp_path, monkeypatch):
    with game(tmp_path) as plugin:
        calc = plugin.battle_system.damage_calculator
        battle = wild(plugin, "岩石巨人", "花蕾鹿")
        base = calc.get_effective_stat(battle, True, "sp_defense")
        battle.weather = "sandstorm"
        assert calc.get_effective_stat(battle, True, "sp_defense") == int(base * 1.3)
        battle.weather = "dark_fog"
        monkeypatch.setattr(random, "random", lambda: 0.85)
        assert not calc.check_hit(battle, True, 100)
        battle.weather = "thunder_field"
        monkeypatch.setattr(random, "random", lambda: 0.0)
        assert "不会陷入睡眠" in text(cast(plugin, battle, "催眠粉", is_player=False)["messages"])
        assert not battle.player_monster["status"]

        seen = {plugin.world_manager.roll_weather("深海秘境") for _ in range(3)}
        assert seen <= {"clear", "rain"}
        for region in plugin.game_config.regions.values():
            assert all(w["weather_id"] in plugin.game_config.weathers for w in region["weather_pool"])


def test_quick_battle_pool_trainer_exp_heal_cost_and_gifts(tmp_path):
    with game(tmp_path, {"debug": {"auto_win": True}}) as plugin:
        async def scenario():
            await register(plugin, level=10)
            pm, forest = plugin.player_manager, plugin.game_config.regions["新手森林"]
            names = {w["monster_id"] for w in forest["wild_monsters"]}
            for _ in range(12):
                await pm.restore_stamina("u", 100)
                await run_cmd(plugin.cmd_battle(FakeEvent("u")))
                foe = plugin.battle_handlers.get_active_battle("test:group:1001", "u").enemy_monster
                level = (await pm.get_team("u"))[0]["level"]
                assert foe["template_id"] in names and foe["level"] <= level
                before = await pm.get_player("u")
                out = text(await run_cmd(plugin.cmd_battle_skill(FakeEvent("u"), 1)))
                after = await pm.get_player("u")
                gained = after["exp"] + sum(i * 1000 for i in range(before["level"], after["level"])) - before["exp"]
                assert gained == foe["level"] * 20 and f"{gained} 训练师经验" in out

            data = (await pm.get_team("u"))[0]
            data["current_hp"] = 1
            await pm.update_monster_from_dict(data["instance_id"], data)
            assert f"消耗 {100 + 5 * data['level']} 金币" in text(await run_cmd(plugin.cmd_heal(FakeEvent("u"))))

            await run_cmd(plugin.cmd_sign(FakeEvent("u")))
            assert await pm.has_item("u", "每日签到宝箱")
            assert "打开了" in text(await run_cmd(plugin.cmd_use_item(FakeEvent("u"), "每日签到宝箱")))

            # 幸运四叶草放在背包里即可生效
            await pm.add_item("u", "幸运四叶草", 2)
            assert await pm.get_catch_multiplier("u") == pytest.approx(1.1)
            await pm.add_item("u", "超级幸运符", 1)
            await run_cmd(plugin.cmd_use_item(FakeEvent("u"), "超级幸运符"))
            assert await pm.get_rare_multiplier("u") == pytest.approx(1.65)

        asyncio.run(scenario())


def test_untouched_default_config_is_upgraded_but_custom_one_is_kept(tmp_path, monkeypatch):
    import json

    from astrbot_stub import install_astrbot_stub

    install_astrbot_stub(tmp_path)
    load = lambda: __import__("astrbot_plugin_spirit.core.config_manager", fromlist=["x"])
    cm = load()
    defaults, data = tmp_path / "defaults", tmp_path / "data"
    defaults.mkdir()

    def write(folder, name, content):
        (folder / name).write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8")

    write(defaults, "default_items.json", {"A": {"name": "旧", "price": 1}})
    write(defaults, "default_bosses.json", {"B": {"name": "旧"}})
    manager = cm.ConfigManager(data, defaults)
    asyncio.run(manager.set_item_async("bosses", "B", {"id": "B", "name": "我改过"}))

    write(defaults, "default_items.json", {"A": {"name": "新", "price": 2}})
    write(defaults, "default_bosses.json", {"B": {"name": "新"}})
    manager = cm.ConfigManager(data, defaults)
    assert manager.items["A"]["name"] == "新" and manager.bosses["B"]["name"] == "我改过"
    assert manager.upgraded_configs == {"items"}
    assert cm.ConfigManager(data, defaults).upgraded_configs == set()


def test_low_hp_survives_reload_and_item_rename(tmp_path):
    with game(tmp_path) as plugin:
        async def scenario():
            from astrbot_plugin_spirit.core.monster import MonsterInstance

            m = await register(plugin)
            for hp in range(1, m.max_hp + 1):
                data = {**m.to_dict(), "current_hp": hp}
                assert MonsterInstance.from_dict(data, plugin.game_config).current_hp == hp
            pm = plugin.player_manager
            await pm.add_item("u", "VIP体力药水", 2)
            await pm.add_item("u", "大体力药水", 1)
            plugin.db.rename_item("VIP体力药水", "大体力药水")
            assert await pm.get_inventory("u") == {"大体力药水": 3}

        asyncio.run(scenario())


def test_detail_list_nickname_and_rename_through_framework_parsing(tmp_path):
    with game(tmp_path) as plugin:
        async def scenario():
            await register(plugin)
            pm = plugin.player_manager
            await pm.add_monster("u", make(plugin, "水灵精", 12))
            await pm.add_monster("u", make(plugin, "岩石巨人", 30))

            async def send(message):
                return text(await send_text(plugin, FakeEvent("u"), message))

            assert "改名为 小 水" in await send("精灵改名 2 小  水")
            assert "改名为 Rocky" in await send("精灵改名 3 Rocky")
            assert "纯数字" in await send("精灵改名 2 1")
            assert "请输入新的昵称" in await send("精灵改名 2")
            assert "精灵改名 <序号> <新名字>" in await send("精灵改名")
            assert "精灵改名 <序号> <新名字>" in await send("精灵改名 烈焰龙 小火")

            # 不填：列出全部精灵，昵称后标明种类
            out = await send("精灵详情")
            for part in ("【我的精灵】(3/", "1. 烈焰龙 Lv.20", "2. 小 水（水灵精） Lv.12", "3. Rocky（岩石巨人）"):
                assert part in out, out
            assert "【我的物品】" not in out

            # 昵称：带空格、不分大小写、只填一部分都可以，与序号输出一致
            assert await send("精灵详情 小 水") == await send("精灵详情 2") == await send("精灵详情 水灵精")
            assert await send("精灵详情 rocky") == await send("精灵详情 rock") == await send("精灵详情 3")

            # 没有的精灵给出提示；完全不存在的名称提示找不到
            out = await send("精灵详情 青叶狐")
            assert out.startswith("❌ 你还没有「青叶狐」") and "【图鉴资料】" in out
            assert "没有找到" in await send("精灵详情 不存在的精灵")

            # 同昵称的不同精灵会互相提示
            await send("精灵改名 3 小 水")
            assert "还有同昵称的精灵，序号" in await send("精灵详情 小 水")

        asyncio.run(scenario())


def test_all_commands_use_parameters_supported_by_framework(tmp_path):
    import inspect

    with game(tmp_path) as plugin:
        for fn in vars(type(plugin)).values():
            if getattr(fn, "_cmd_name", None):
                kinds = {p.kind for p in inspect.signature(fn).parameters.values()}
                assert kinds == {inspect.Parameter.POSITIONAL_OR_KEYWORD}, fn._cmd_name
