"""
玩家相关指令处理器
- 注册、信息查看、治疗、排行榜等
"""

from astrbot.api.event import filter, AstrMessageEvent
from astrbot.api import logger
from astrbot.api.message_components import Image
from astrbot.core.utils.session_waiter import session_waiter, SessionController, SessionFilter

from typing import TYPE_CHECKING
import asyncio
import random

from ..core.battle.item_effects import MEDICINE_TYPES, apply_medicine, medicine_block_reason
from ..core.lunar import is_spring_festival
from ..draw import get_help_image_bytes
from .growth_items import is_growth_item, use_growth_item

if TYPE_CHECKING:
    from ..main import MonsterGamePlugin


STAMINA_POTION_DAILY_LIMIT = 3  # 每天最多使用的体力药水数量
NEWBIE_GIFT = "新手大礼包"
DAILY_CHEST = "每日签到宝箱"
FESTIVAL_GIFT = "春节福袋"


class UserSessionFilter(SessionFilter):
    """按用户隔离的会话过滤器（同一个群里不同用户有独立会话）"""
    
    def __init__(self, user_id: str):
        self.user_id = user_id
    
    def filter(self, event: AstrMessageEvent) -> str:
        """返回 unified_msg_origin + user_id 作为会话标识符"""
        return f"{event.unified_msg_origin}:{self.user_id}"


class PlayerHandlers:
    """玩家相关指令处理器"""

    def __init__(self, plugin: "MonsterGamePlugin"):
        self.plugin = plugin
        self.config = plugin.game_config  # 游戏配置（精灵/技能等）
        self.pm = plugin.player_manager
        self.db = plugin.db

    def _get_monster_instance_class(self):
        """延迟导入避免循环引用"""
        from ..core import MonsterInstance
        return MonsterInstance

    async def cmd_start(self, event: AstrMessageEvent):
        """
        注册指令
        指令: 精灵注册
        """
        user_id = event.get_sender_id()
        user_name = event.get_sender_name()

        exists = await self.pm.player_exists(user_id)
        if exists:
            monsters = await self.pm.get_monsters(user_id)
            if monsters:
                yield event.plain_result(
                    "🎮 你已经是训练师了！\n"
                    "发送「精灵帮助」查看所有指令"
                )
                return
        else:
            # 创建玩家（使用插件配置的最大体力值）
            await self.pm.create_player(user_id, user_name)
            await self.pm.update_player(user_id, {
                "stamina": self.plugin.max_stamina,
                "max_stamina": self.plugin.max_stamina,
            })

        yield event.plain_result(
            f"🎉 欢迎来到精灵世界，{user_name}！\n\n"
            "请选择你的初始伙伴：\n"
            "━━━━━━━━━━━━\n"
            "1️⃣ 烈焰龙 🔥 火系 - 攻击型\n"
            "2️⃣ 水灵精 💧 水系 - 平衡型\n"
            "3️⃣ 青叶狐 🌿 草系 - 速度型\n"
            "━━━━━━━━━━━━\n"
            "请回复 1、2 或 3"
        )

        MonsterInstance = self._get_monster_instance_class()

        @session_waiter(timeout=60, record_history_chains=False)
        async def choose_starter(controller: SessionController, ev: AstrMessageEvent):
            choice = ev.message_str.strip()

            starter_map = {
                "1": "烈焰龙",
                "2": "水灵精",
                "3": "青叶狐"
            }

            if choice not in starter_map:
                await ev.send(ev.plain_result("请回复 1、2 或 3 选择你的伙伴~"))
                controller.keep(timeout=60, reset_timeout=True)
                return

            template_id = starter_map[choice]
            template = self.config.get_item("monsters", template_id)

            if not template:
                await ev.send(ev.plain_result("❌ 精灵数据异常，请联系管理员"))
                controller.stop()
                return

            # 创建精灵实例
            monster = MonsterInstance.from_template(
                template=template,
                level=5,
                config_manager=self.config,
                trainer_id=user_id,
                trainer_name=user_name,
                caught_region="starter"
            )

            # 添加到背包并设为队伍
            await self.pm.add_monster(user_id, monster)
            await self.pm.set_team(user_id, [monster.instance_id])

            gift_line = ""
            if self.config.get_item("items", NEWBIE_GIFT):
                await self.pm.add_item(user_id, NEWBIE_GIFT, 1)
                gift_line = f"🎁 获得{NEWBIE_GIFT}，发送「精灵使用 {NEWBIE_GIFT}」打开\n"

            await ev.send(ev.plain_result(
                f"🎊 太棒了！{template['name']} 成为了你的伙伴！\n\n"
                f"{monster.get_summary(self.config)}\n\n"
                "━━━━━━━━━━━━\n"
                f"{gift_line}"
                "发送「精灵背包」查看你的精灵\n"
                "发送「精灵探索 新手森林」开始冒险\n"
                "发送「精灵帮助」查看更多指令"
            ))
            controller.stop()

        try:
            await choose_starter(event, session_filter=UserSessionFilter(user_id))
        except TimeoutError:
            yield event.plain_result("⏰ 选择超时啦，请重新发送「精灵注册」选择初始伙伴")
        finally:
            event.stop_event()


    async def cmd_info(self, event: AstrMessageEvent):
        """
        查看个人信息
        指令: 精灵状态
        """
        user_id = event.get_sender_id()

        if not await self.pm.player_exists(user_id):
            yield event.plain_result("❌ 你还不是训练师哦，发送「精灵注册」开始游戏")
            return

        info_text = await self.pm.get_player_info_text(user_id)
        yield event.plain_result(info_text)

    async def cmd_heal(self, event: AstrMessageEvent):
        """
        治疗所有精灵
        指令: 精灵治疗
        """
        user_id = event.get_sender_id()

        player = await self.pm.get_player(user_id)
        if not player:
            yield event.plain_result("❌ 你还不是训练师哦，发送「精灵注册」")
            return

        # 治疗费用 = 基础费用 + 出战队伍等级总和 × 每级费用
        team = await self.pm.get_team(user_id)
        heal_cost = self.plugin.heal_cost + self.plugin.heal_cost_per_level * sum(m.get("level", 1) for m in team)

        if player["coins"] < heal_cost:
            yield event.plain_result(
                f"❌ 金币不足！\n"
                f"治疗需要 {heal_cost} 金币\n"
                f"当前金币: {player['coins']}"
            )
            return

        monsters = await self.pm.get_monsters(user_id)
        if all(m["current_hp"] >= m["max_hp"] and not m.get("status") for m in monsters):
            yield event.plain_result("💚 你的精灵都很健康，不需要治疗~")
            return

        if not await self.pm.spend_coins(user_id, heal_cost):
            yield event.plain_result(f"❌ 金币不足！治疗需要 {heal_cost} 金币")
            return
        healed = await self.pm.heal_all_monsters(user_id)
        yield event.plain_result(
            f"💚 治疗完成！\n"
            f"已恢复 {healed} 只精灵的HP和状态\n"
            f"消耗 {heal_cost} 金币"
        )

    async def cmd_rank(self, event: AstrMessageEvent, rank_type: str = "胜场"):
        """
        查看排行榜
        指令: 精灵排行 [类型]
        类型: 胜场/等级/金币/钻石/精灵/爬塔/切磋
        """
        type_map = {
            "胜场": "wins",
            "胜利": "wins",
            "等级": "level",
            "金币": "coins",
            "钱": "coins",
            "钻石": "diamonds",
            "精灵": "monsters",
            "收集": "monsters",
            "图鉴": "monsters",
            "爬塔": "tower",
            "无尽塔": "tower",
            "切磋": "pvp",
            "积分": "pvp",
        }

        order_by = type_map.get(rank_type, "wins")
        text = await self.pm.get_leaderboard_text(order_by, limit=10)
        yield event.plain_result(text)


    async def cmd_help(self, event: AstrMessageEvent):
        """
        返回指令帮助图片，渲染失败时降级为纯文本
        指令: 精灵帮助
        """
        prefix = self.plugin.get_command_prefix(event)
        try:
            png_bytes = await asyncio.to_thread(get_help_image_bytes, prefix)
            yield event.chain_result([Image.fromBytes(png_bytes)])
            return
        except Exception as e:
            logger.warning(f"帮助图片渲染失败，降级为纯文本: {e}")

        help_text = (
            "🎮 精灵对战 · 指令总览\n"
            "━━━━━━━━━━━━\n\n"
            "📌 基础指令\n"
            "精灵注册 - 成为训练师并选择初始伙伴\n"
            "精灵状态 - 查看个人信息、体力与战绩\n"
            "精灵签到 - 每日签到领取金币、经验与体力\n"
            "精灵治疗 - 恢复所有精灵血量与状态\n"
            "精灵排行 [胜场|等级|金币|钻石|精灵|爬塔|切磋] - 查看全服排行榜\n"
            "精灵帮助 - 显示本帮助（别名：精灵菜单）\n\n"
            "📌 精灵与背包\n"
            "精灵背包 [精灵|物品] - 一页查看货币、精灵与道具\n"
            "精灵详情 [序号|名称|昵称] - 不填列出全部精灵，填写后查看全部资料，也可查道具、技能、首领\n"
            "精灵队伍 - 查看当前出战队伍\n"
            "精灵上阵 <序号> - 从背包上阵精灵到队伍\n"
            "精灵下阵 <位置> - 将精灵从队伍移回背包\n"
            "精灵进化 [序号] - 查看可进化列表或进化指定精灵\n"
            "精灵改名 <序号> <新名> - 给精灵起昵称\n"
            "精灵放生 <序号> - 放生精灵（不可逆）\n"
            "精灵学习 <序号> [技能] [替换位置] - 学习或替换技能\n\n"
            "📌 冒险与探索\n"
            "精灵区域 - 查看可探索区域与解锁条件\n"
            "精灵探索 [区域名] - 进入迷雾地图探索\n"
            f"{prefix}A1~H8 - 探索中移动到指定坐标\n"
            "精灵地图 - 查看当前探索地图\n"
            "精灵战斗 - 发起快速野外战斗\n"
            "精灵退出 - 退出当前战斗，或结算离开探索地图\n\n"
            "📌 挑战玩法\n"
            "精灵爬塔 - 查看无尽塔下一层并领取每日补给\n"
            "精灵爬塔 挑战 - 挑战下一层\n"
            "精灵切磋 <@玩家> - 邀请玩家对战\n"
            "精灵切磋 接受/拒绝 - 回应切磋邀请\n\n"
            "📌 战斗内指令\n"
            "精灵技能 <1~4> - 释放对应技能\n"
            "精灵捕捉 [精灵球名] - 查看可用球或捕捉野生精灵\n"
            "精灵道具 [物品名] - 查看或使用战斗道具\n"
            "精灵切换 [序号] - 查看或切换出战精灵\n\n"
            "📌 商店与使用\n"
            "精灵商店 [分类] - 查看商店商品\n"
            "精灵购买 <物品> [数量] - 购买道具\n"
            "精灵出售 <物品> [数量] - 出售背包道具\n"
            "精灵使用 <物品> [精灵序号] - 使用药水/糖果/装备/材料等道具"
        )
        yield event.plain_result(help_text)

    async def cmd_sign(self, event: AstrMessageEvent):
        """
        每日签到
        指令: 精灵签到
        """
        user_id = event.get_sender_id()

        # 检查是否启用签到
        if not self.plugin.daily_reward_enabled:
            yield event.plain_result("❌ 签到功能已关闭")
            return

        player = await self.pm.get_player(user_id)
        if not player:
            yield event.plain_result("❌ 你还不是训练师哦，发送「精灵注册」")
            return

        from datetime import datetime
        today = datetime.now().strftime("%Y-%m-%d")
        last_sign = player.get("last_daily_reward")

        if last_sign == today:
            yield event.plain_result("📅 今天已经签到过啦，明天再来吧~")
            return

        # 使用插件配置的签到奖励（自动兼容下限大于上限）
        c_min = max(0, int(self.plugin.daily_coins_min))
        c_max = max(c_min, int(self.plugin.daily_coins_max))
        e_min = max(0, int(self.plugin.daily_exp_min))
        e_max = max(e_min, int(self.plugin.daily_exp_max))
        coins = random.randint(c_min, c_max)
        exp = random.randint(e_min, e_max)
        stamina = max(0, int(self.plugin.daily_stamina_reward))

        await self.pm.add_currency(user_id, coins=coins)
        await self.pm.add_exp(user_id, exp)
        await self.pm.restore_stamina(user_id, stamina)
        await self.pm.update_player(user_id, {"last_daily_reward": today})

        card_line = ""
        card = await self.pm.get_monthly_card(user_id)
        if card:
            await self.pm.add_currency(user_id, diamonds=card["value"])
            card_line = f"🎫 月卡钻石 +{card['value']}（有效期至 {card['expires_at'][:10]}）\n"

        gifts = [DAILY_CHEST] + ([FESTIVAL_GIFT] if is_spring_festival(datetime.now().date()) else [])
        for gift in gifts:
            if self.config.get_item("items", gift):
                await self.pm.add_item(user_id, gift, 1)
                card_line += f"🎁 {gift} x1（发送「精灵使用 {gift}」打开）\n"

        yield event.plain_result(
            f"📅 签到成功！\n"
            f"━━━━━━━━━━━━\n"
            f"💰 金币 +{coins}\n"
            f"✨ 经验 +{exp}\n"
            f"⚡ 体力 +{stamina}\n"
            f"{card_line}"
            f"━━━━━━━━━━━━\n"
            f"明天继续签到有惊喜哦~"
        )

    # ==================== 商店系统 ====================

    def _get_currency_icon(self, currency: str) -> str:
        """获取货币图标"""
        return "💎" if currency == "diamonds" else "💰"

    def _get_item_type_name(self, item_type: str) -> str:
        """获取物品类型名称"""
        type_names = {
            "capture": "捕捉", "heal": "治疗", "revive": "复活",
            "evolution": "进化", "stamina": "体力", "exp": "经验",
            "buff": "增益", "tool": "道具", "gift": "礼包", "material": "材料",
            "special": "特殊", "subscription": "订阅", "equipment": "装备",
        }
        return type_names.get(item_type, "其他")

    async def cmd_shop(self, event: AstrMessageEvent, category: str = ""):
        """
        查看商店
        指令: /精灵 商店 [分类]
        """
        user_id = event.get_sender_id()
        player = await self.pm.get_player(user_id)
        if not player:
            yield event.plain_result("❌ 你还不是训练师哦，发送「精灵注册」")
            return

        # 获取所有可购买物品
        all_items = self.config.items
        shop_items = {k: v for k, v in all_items.items()
                      if v.get("shop_available", False) and v.get("price", 0) > 0}

        if not shop_items:
            yield event.plain_result("🏪 商店暂时没有商品出售~")
            return

        # 分类筛选
        category_map = {
            "精灵球": "capture", "球": "capture", "药水": "heal", "治疗": "heal",
            "复活": "revive", "进化石": "evolution", "进化": "evolution",
            "体力": "stamina", "经验": "exp", "糖果": "exp",
            "增益": "buff", "护符": "buff", "道具": "tool", "礼包": "gift",
            "材料": "material", "特殊": "special",
        }
        filter_type = category_map.get(category, "")
        if filter_type:
            shop_items = {k: v for k, v in shop_items.items() if v.get("type") == filter_type}
            if not shop_items:
                yield event.plain_result(f"🏪 没有找到 [{category}] 类型的商品")
                return

        # 按货币类型分组
        coins_items = [v for v in shop_items.values() if v.get("currency", "coins") == "coins"]
        diamonds_items = [v for v in shop_items.values() if v.get("currency") == "diamonds"]

        text = "🏪 精灵商店\n━━━━━━━━━━━━\n"
        text += f"💰 金币: {player['coins']}  💎 钻石: {player['diamonds']}\n"
        text += "━━━━━━━━━━━━\n"

        if coins_items:
            text += "\n💰 【金币商品】\n"
            for item in sorted(coins_items, key=lambda x: x.get("price", 0)):
                stars = "★" * item.get("rarity", 1)
                text += f"  {stars} {item['name']} - 💰{item['price']}\n"

        if diamonds_items:
            text += "\n💎 【钻石商品】\n"
            for item in sorted(diamonds_items, key=lambda x: x.get("price", 0)):
                stars = "★" * item.get("rarity", 1)
                text += f"  {stars} {item['name']} - 💎{item['price']}\n"

        text += "\n━━━━━━━━━━━━\n"
        text += "💡 购买: 精灵购买 物品名 [数量]\n"
        text += "💡 分类: 精灵球/药水/复活/进化石/体力/经验/增益/道具/材料/特殊/礼包"
        yield event.plain_result(text)

    async def cmd_buy(self, event: AstrMessageEvent, item_name: str = "", amount: int = 1):
        """
        购买物品
        指令: /精灵 购买 物品名 [数量]
        """
        user_id = event.get_sender_id()
        player = await self.pm.get_player(user_id)
        if not player:
            yield event.plain_result("❌ 你还不是训练师哦，发送「精灵注册」")
            return

        if not item_name:
            yield event.plain_result("❌ 请指定要购买的物品\n用法: 精灵购买 物品名 [数量]")
            return

        if amount < 1 or amount > 99:
            yield event.plain_result("❌ 购买数量必须在1-99之间")
            return

        # 查找物品（支持模糊匹配）
        item = self.config.get_item("items", item_name)
        if not item:
            for k, v in self.config.items.items():
                if item_name in k or item_name in v.get("name", ""):
                    item = v
                    break

        if not item:
            yield event.plain_result(f"❌ 找不到物品: {item_name}")
            return

        if not item.get("shop_available", False) or item.get("price", 0) <= 0:
            yield event.plain_result(f"❌ {item['name']} 不在商店出售")
            return

        currency = item.get("currency", "coins")
        total_cost = item["price"] * amount

        # 检查并扣除货币
        if currency == "diamonds":
            if player["diamonds"] < total_cost:
                yield event.plain_result(f"❌ 钻石不足！需要💎{total_cost}，拥有💎{player['diamonds']}")
                return
            paid = await self.pm.spend_diamonds(user_id, total_cost)
        else:
            if player["coins"] < total_cost:
                yield event.plain_result(f"❌ 金币不足！需要💰{total_cost}，拥有💰{player['coins']}")
                return
            paid = await self.pm.spend_coins(user_id, total_cost)

        if not paid:
            yield event.plain_result("❌ 余额不足，购买失败")
            return

        # 添加物品
        new_count = await self.pm.add_item(user_id, item["id"], amount)
        icon = self._get_currency_icon(currency)
        yield event.plain_result(
            f"🛒 购买成功！\n━━━━━━━━━━━━\n"
            f"物品: {item['name']} x{amount}\n"
            f"花费: {icon}{total_cost}\n"
            f"当前持有: {new_count}个"
        )

    async def cmd_sell(self, event: AstrMessageEvent, item_name: str = "", amount: int = 1):
        """
        出售物品
        指令: /精灵 出售 物品名 [数量]
        """
        user_id = event.get_sender_id()
        player = await self.pm.get_player(user_id)
        if not player:
            yield event.plain_result("❌ 你还不是训练师哦，发送「精灵注册」")
            return

        if not item_name:
            yield event.plain_result("❌ 请指定要出售的物品\n用法: 精灵出售 物品名 [数量]")
            return

        if amount < 1:
            yield event.plain_result("❌ 出售数量必须大于0")
            return

        # 查找物品
        item = self.config.get_item("items", item_name)
        if not item:
            for k, v in self.config.items.items():
                if item_name in k or item_name in v.get("name", ""):
                    item = v
                    break

        if not item:
            yield event.plain_result(f"❌ 找不到物品: {item_name}")
            return

        if not item.get("sellable", False) or item.get("sell_price", 0) <= 0:
            yield event.plain_result(f"❌ {item['name']} 无法出售")
            return

        # 检查背包
        inventory = await self.pm.get_inventory(user_id)
        owned = inventory.get(item["id"], 0)
        if owned < amount:
            yield event.plain_result(f"❌ 物品不足！需要{amount}个，拥有{owned}个")
            return

        # 扣除物品，获得金币
        if not await self.pm.use_item(user_id, item["id"], amount):
            yield event.plain_result("❌ 物品不足，出售失败")
            return
        total_earn = item["sell_price"] * amount
        await self.pm.add_currency(user_id, coins=total_earn)

        yield event.plain_result(
            f"💸 出售成功！\n━━━━━━━━━━━━\n"
            f"物品: {item['name']} x{amount}\n"
            f"获得: 💰{total_earn}\n"
            f"剩余: {owned - amount}个"
        )

    async def cmd_use_item(self, event: AstrMessageEvent, item_name: str = "", target: int = 1, extra: str = ""):
        """
        使用物品
        指令: 精灵使用 物品名 [精灵序号] [特训属性|技能位置]
        """
        user_id = event.get_sender_id()
        player = await self.pm.get_player(user_id)
        if not player:
            yield event.plain_result("❌ 你还不是训练师哦，发送「精灵注册」")
            return

        if not item_name:
            yield event.plain_result("❌ 请指定要使用的物品\n用法: 精灵使用 物品名 [精灵序号]")
            return

        # 查找物品
        item = self.config.get_item("items", item_name)
        if not item:
            for k, v in self.config.items.items():
                if item_name in k or item_name in v.get("name", ""):
                    item = v
                    break

        if not item:
            yield event.plain_result(f"❌ 找不到物品: {item_name}")
            return

        if not await self.pm.has_item(user_id, item["id"]):
            yield event.plain_result(f"❌ 你没有 {item['name']}")
            return

        item_type = item.get("type", "")
        effect = item.get("effect") or {}

        # 战斗中的队伍数据以战斗为准，此时改动精灵会被战斗结果覆盖
        if (item_type in (*MEDICINE_TYPES, "revive", "exp", "special") or is_growth_item(item)) and \
                self.plugin.battle_handlers.has_active_battle(user_id):
            yield event.plain_result(f"⚔️ 战斗中不能这样使用 {item['name']}，药品和强化剂请发送「精灵道具 物品名」")
            return

        async def consume(amount: int = 1) -> bool:
            return await self.pm.use_item(user_id, item["id"], amount)

        missing = f"❌ 你没有足够的 {item['name']}"

        # 进化石、装备、特训与强化材料
        if is_growth_item(item):
            monsters = await self.pm.get_monsters(user_id)
            if target < 1 or target > len(monsters):
                yield event.plain_result(f"❌ 请指定正确的精灵序号 (1-{len(monsters)})" if monsters else "❌ 你还没有精灵")
                return
            yield event.plain_result(
                await use_growth_item(self.plugin, user_id, item, monsters[target - 1], str(extra), consume)
            )

        # 治疗药水
        elif item_type in MEDICINE_TYPES:
            monsters = await self.pm.get_monsters(user_id)
            if not monsters:
                yield event.plain_result("❌ 你还没有精灵")
                return
            if target < 1 or target > len(monsters):
                yield event.plain_result(f"❌ 请指定正确的精灵序号 (1-{len(monsters)})")
                return

            monster = monsters[target - 1]
            reason = medicine_block_reason(monster, item)
            if reason:
                yield event.plain_result(f"❌ {reason}")
                return
            if not await consume():
                yield event.plain_result(missing)
                return
            messages = apply_medicine(monster, item)
            await self.pm.update_monster_from_dict(monster["instance_id"], monster)

            yield event.plain_result(
                f"💊 使用了 {item['name']}！\n" + "\n".join(messages)
                + f"\nHP: {monster['current_hp']}/{monster['max_hp']}"
            )

        # 体力药水
        elif item_type == "stamina":
            cap_bonus = int(effect.get("bonus_max_stamina") or 0)
            if player["stamina"] >= player["max_stamina"] and not cap_bonus:
                yield event.plain_result("⚡ 体力已满，不需要使用")
                return
            if not await consume():
                yield event.plain_result(missing)
                return
            left = await self.pm.use_daily_quota(user_id, "stamina_potion", STAMINA_POTION_DAILY_LIMIT)
            if left < 0:
                await self.pm.add_item(user_id, item["id"], 1)
                yield event.plain_result(f"❌ 今天已经用过 {STAMINA_POTION_DAILY_LIMIT} 瓶体力药水，明天再来吧（道具未消耗）")
                return
            if cap_bonus:
                await self.pm.extend_stamina_cap(user_id, cap_bonus, int(effect.get("bonus_duration_hours", 24)))
                player = await self.pm.get_player(user_id)
            restore = effect.get("restore_stamina", 30)
            new_stamina = await self.pm.restore_stamina(user_id, restore)
            yield event.plain_result(
                f"⚡ 使用了 {item['name']}！\n"
                f"体力恢复了 {max(0, new_stamina - player['stamina'])} 点，当前: {new_stamina}/{player.get('max_stamina', 100)}\n"
                f"今天还能使用 {left} 瓶体力药水"
            )

        # 经验糖果
        elif item_type == "exp":
            monsters = await self.pm.get_monsters(user_id)
            if not monsters:
                yield event.plain_result("❌ 你还没有精灵")
                return
            if target < 1 or target > len(monsters):
                yield event.plain_result(f"❌ 请指定正确的精灵序号 (1-{len(monsters)})")
                return

            monster = monsters[target - 1]
            if monster.get("level", 1) >= 100:
                yield event.plain_result("❌ 该精灵已满级")
                return
            if not await consume():
                yield event.plain_result(missing)
                return
            exp_amount = effect.get("give_exp", 100)

            from ..core import MonsterInstance
            monster_inst = MonsterInstance.from_dict(monster, self.config)
            result = monster_inst.add_exp(exp_amount, self.config)
            await self.pm.update_monster(monster_inst)

            text = f"🍬 使用了 {item['name']}！\n"
            text += f"{monster_inst.get_display_name()} 获得了 {exp_amount} 经验"
            if result.get("leveled_up"):
                text += f"\n🎉 升级了！Lv.{result['old_level']} → Lv.{result['new_level']}"
                for line in monster_inst.describe_new_skills(result, self.config):
                    text += f"\n{line}"
                if result.get("can_evolve"):
                    text += f"\n✨ 可以进化了！发送「精灵进化 {target}」"
            yield event.plain_result(text)

        # 礼包
        elif item_type == "gift":
            if not await consume():
                yield event.plain_result(missing)
                return
            coins = int(effect.get("coins") or 0)
            if effect.get("coins_max"):
                coins += random.randint(effect.get("coins_min", 0), effect["coins_max"])
            diamonds = 0
            if effect.get("diamonds_max"):
                diamonds = random.randint(effect.get("diamonds_min", 0), effect["diamonds_max"])
            gained = dict(effect.get("items") or {})
            if effect.get("possible_items"):
                picked = random.choice(effect["possible_items"])
                gained[picked] = gained.get(picked, 0) + 1

            await self.pm.add_currency(user_id, coins=coins, diamonds=diamonds)
            lines = [f"🎁 打开了 {item['name']}！获得："]
            if coins:
                lines.append(f"💰 金币 x{coins}")
            if diamonds:
                lines.append(f"💎 钻石 x{diamonds}")
            for gained_id, count in gained.items():
                await self.pm.add_item(user_id, gained_id, count)
                gained_item = self.config.get_item("items", gained_id) or {}
                lines.append(f"📦 {gained_item.get('name', gained_id)} x{count}")
            yield event.plain_result("\n".join(lines))

        # 复活药
        elif item_type == "revive":
            monsters = await self.pm.get_monsters(user_id)
            if not monsters:
                yield event.plain_result("❌ 你还没有精灵")
                return
            if target < 1 or target > len(monsters):
                yield event.plain_result(f"❌ 请指定正确的精灵序号 (1-{len(monsters)})")
                return

            monster = monsters[target - 1]
            if monster["current_hp"] > 0:
                yield event.plain_result(f"❌ {monster.get('nickname') or monster['name']} 还活着，不需要复活")
                return

            if not await consume():
                yield event.plain_result(missing)
                return
            heal_percent = effect.get("heal_percent", 50)
            max_hp = monster["stats"]["hp"]
            new_hp = max(1, int(max_hp * heal_percent / 100))
            monster["current_hp"] = new_hp
            monster["status"] = None
            await self.pm.update_monster_from_dict(monster["instance_id"], monster)

            yield event.plain_result(
                f"💖 使用了 {item['name']}！\n"
                f"{monster.get('nickname') or monster['name']} 复活了！HP: {new_hp}/{max_hp}"
            )

        # ==================== 增益道具 (buff) ====================
        elif item_type == "buff":
            buff_type = effect.get("buff_type", "")
            buff_value = effect.get("buff_value", 1.5)
            duration = effect.get("duration_minutes", 30)

            # 持续性增益道具 - 可在背包中使用
            if buff_type in ["catch_rate", "exp_rate", "coin_rate"]:
                if not await consume():
                    yield event.plain_result(missing)
                    return
                # 使用 PlayerManager 的 add_buff 方法
                success = await self.pm.add_buff(
                    user_id=user_id,
                    buff_type=buff_type,
                    buff_value=buff_value,
                    duration_minutes=duration,
                    source=item["name"]
                )

                if success:
                    rare_bonus = effect.get("rare_encounter_bonus")
                    if rare_bonus:
                        await self.pm.add_buff(user_id, "rare_encounter", rare_bonus, duration, item["name"])
                    buff_names = {
                        "catch_rate": "🎯 捕捉率",
                        "exp_rate": "📈 经验获取",
                        "coin_rate": "💰 金币获取"
                    }
                    percent = int((buff_value - 1) * 100)

                    # 管理员日志
                    logger.info(
                        f"[道具使用] 玩家 {user_id} 使用 {item['name']} - {buff_names.get(buff_type, buff_type)} +{percent}%，持续 {duration} 分钟")

                    yield event.plain_result(
                        f"✨ 使用成功！\n"
                        f"━━━━━━━━━━━━\n"
                        f"📦 道具: {item['name']}\n"
                        f"🎯 效果: {buff_names.get(buff_type, buff_type)} +{percent}%"
                        + (f"，稀有遇见率 +{round((rare_bonus - 1) * 100)}%" if rare_bonus else "") + "\n"
                        f"⏱️ 持续: {duration} 分钟\n"
                        f"━━━━━━━━━━━━\n"
                        f"💡 在探索和战斗中将自动生效！"
                    )
                else:
                    await self.pm.add_item(user_id, item["id"], 1)
                    yield event.plain_result("❌ 已有更强的同类增益在生效，道具未消耗")
                return

            # 战斗增益道具 - 只能在战斗中使用
            else:
                yield event.plain_result(
                    f"⚔️ {item['name']} 是战斗增益道具\n"
                    f"━━━━━━━━━━━━\n"
                    f"📋 效果: {item.get('description', '提升战斗属性')}\n"
                    f"━━━━━━━━━━━━\n"
                    f"⚠️ 此道具只能在战斗中使用！\n"
                    f"进入战斗后，发送「精灵道具 {item['name']}」使用"
                )
                return

        # ==================== 特殊道具 (special) ====================
        elif item_type == "special":
            item_id = item["id"]
            monsters = await self.pm.get_monsters(user_id)
            if not monsters:
                yield event.plain_result("❌ 你还没有精灵")
                return
            if target < 1 or target > len(monsters):
                yield event.plain_result(f"❌ 请指定正确的精灵序号 (1-{len(monsters)})")
                return

            monster = monsters[target - 1]
            from ..core import MonsterInstance
            monster_inst = MonsterInstance.from_dict(monster, self.config)

            # 属性重置药剂 - 重置个体值
            if "属性重置" in item["name"] or effect.get("reset_ivs"):
                from ..core.formulas import GameFormulas
                old_ivs = monster_inst.ivs.copy()
                old_total = sum(old_ivs.values())

                # 30%概率获得更好的IV
                bonus_chance = effect.get("bonus_chance", 0.3)
                if random.random() < bonus_chance:
                    new_ivs = GameFormulas.generate_ivs(min_iv=10, max_iv=31, guaranteed_max=2)
                else:
                    new_ivs = GameFormulas.generate_ivs()

                if not await consume():
                    yield event.plain_result(missing)
                    return
                monster_inst.ivs = new_ivs
                monster_inst.recalculate_stats(self.config)
                await self.pm.update_monster(monster_inst)

                new_total = sum(new_ivs.values())
                improvement = new_total - old_total

                text = f"⚗️ 使用了 {item['name']}！\n"
                text += f"{monster_inst.get_display_name()} 的个体值已重置！\n"
                text += f"━━━━━━━━━━━━\n"
                text += f"IV总和: {old_total} → {new_total}"
                if improvement > 0:
                    text += f" (↑+{improvement} 🎉)"
                elif improvement < 0:
                    text += f" (↓{improvement})"
                else:
                    text += " (→持平)"
                yield event.plain_result(text)

            # 技能遗忘药 - 遗忘一个技能
            elif "技能遗忘" in item["name"] or effect.get("forget_skill"):
                if len(monster_inst.skills) <= 1:
                    yield event.plain_result(f"❌ {monster_inst.get_display_name()} 至少要保留 1 个技能")
                    return
                slot = int(extra) if str(extra).isdecimal() else len(monster_inst.skills)
                if not 1 <= slot <= len(monster_inst.skills):
                    yield event.plain_result(f"❌ 技能位置应为 1 到 {len(monster_inst.skills)}")
                    return
                if not await consume():
                    yield event.plain_result(missing)
                    return

                # 遗忘指定位置的技能，默认最后一个
                forgotten_skill_id = monster_inst.skills[slot - 1]
                skill_info = self.config.get_item("skills", forgotten_skill_id)
                skill_name = skill_info.get("name", forgotten_skill_id) if skill_info else forgotten_skill_id

                monster_inst.forget_skill(forgotten_skill_id)
                await self.pm.update_monster(monster_inst)

                yield event.plain_result(
                    f"💫 使用了 {item['name']}！\n"
                    f"{monster_inst.get_display_name()} 遗忘了技能 [{skill_name}]！\n"
                    f"当前技能槽位: {len(monster_inst.skills)}/4"
                )

            # 技能学习器 - 学习随机新技能
            elif "技能学习" in item["name"] or effect.get("learn_skill"):
                if len(monster_inst.skills) >= 4:
                    yield event.plain_result(f"❌ {monster_inst.get_display_name()} 技能槽已满，请先使用技能遗忘药")
                    return

                # 获取精灵可学习的技能（根据属性）
                all_skills = self.config.skills
                monster_types = monster_inst.types if isinstance(monster_inst.types, list) else [monster_inst.types]

                # 筛选适合该精灵的技能
                available_skills = []
                for skill_id, skill_data in all_skills.items():
                    if skill_id in monster_inst.skills:
                        continue  # 跳过已学会的
                    skill_type = skill_data.get("type", "")
                    # 可学习同属性技能或普通属性技能
                    if skill_type in monster_types or skill_type == "normal":
                        available_skills.append((skill_id, skill_data))

                if not available_skills:
                    yield event.plain_result(f"❌ 没有找到 {monster_inst.get_display_name()} 可以学习的新技能")
                    return

                # 随机选择一个技能
                new_skill_id, new_skill_data = random.choice(available_skills)
                if not await consume():
                    yield event.plain_result(missing)
                    return
                monster_inst.learn_skill(new_skill_id)
                await self.pm.update_monster(monster_inst)

                yield event.plain_result(
                    f"📚 使用了 {item['name']}！\n"
                    f"{monster_inst.get_display_name()} 学会了新技能 [{new_skill_data.get('name', new_skill_id)}]！\n"
                    f"威力: {new_skill_data.get('power', 0)} | 类型: {new_skill_data.get('type', '普通')}"
                )

            else:
                yield event.plain_result(
                    f"❌ {item['name']} 的特殊效果尚未实现\n"
                    f"请联系管理员配置此道具的效果"
                )

        # ==================== 订阅类道具 (subscription) ====================
        elif item_type == "subscription":
            daily = int(effect.get("daily_diamonds", 30))
            days = int(effect.get("duration_days", 30))
            had_card = await self.pm.get_monthly_card(user_id) is not None
            if not await consume():
                yield event.plain_result(missing)
                return
            last_day = await self.pm.activate_monthly_card(user_id, daily, days)

            from datetime import datetime
            text = f"🎫 激活了 {item['name']}！有效期至 {last_day}\n每天签到时额外领取 💎{daily} 钻石"
            # 今天已经签到过，补发当天这份
            if player.get("last_daily_reward") == datetime.now().strftime("%Y-%m-%d") and not had_card:
                await self.pm.add_currency(user_id, diamonds=daily)
                text += f"\n✅ 今天已签到，已补发 💎{daily}"
            yield event.plain_result(text)

        # ==================== 探索道具 (tool) ====================
        elif item_type == "tool":
            exp_map = self.plugin.world_manager.get_active_map(user_id)
            if not exp_map:
                yield event.plain_result(f"❌ {item['name']} 只能在探索地图时使用")
                return
            if effect.get("teleport"):
                if self.plugin.battle_handlers.has_active_battle(user_id):
                    yield event.plain_result("⚔️ 战斗中不能传送，请先结束战斗")
                    return
                if not await consume():
                    yield event.plain_result(missing)
                    return
                goal = self.plugin.world_manager.teleport_to_goal(user_id)
                if not goal:
                    await self.pm.add_item(user_id, item["id"], 1)
                    yield event.plain_result("💡 目的地就在你身旁，道具未消耗")
                    return
                yield event.plain_result(f"🌀 使用了 {item['name']}，传送到了{goal}身旁！")
                async for result in self.plugin.explore_handlers.cmd_map(event):
                    yield result
                return
            if not effect.get("reveal_map"):
                yield event.plain_result(f"❌ {item['name']} 的效果尚未实现，道具未消耗")
                return
            if all(c.is_visible or c.is_explored for c in exp_map.cells.values()):
                yield event.plain_result("🗺️ 地图已经全部可见，道具未消耗")
                return
            if not await consume():
                yield event.plain_result(missing)
                return
            for cell in exp_map.cells.values():
                cell.is_visible = True
            yield event.plain_result(f"📡 使用了 {item['name']}，整张地图已显示！")
            async for result in self.plugin.explore_handlers.cmd_map(event):
                yield result

        # ==================== 可兑换材料 ====================
        elif effect.get("exchange_count"):
            need = int(effect["exchange_count"])
            result_id = effect.get("exchange_result", "")
            if result_id == "random_stone":
                stones = [k for k, v in self.config.items.items() if v.get("type") == "evolution"]
                result_id = random.choice(stones) if stones else ""
            elif result_id == "random_equipment":
                equips = [
                    k for k, v in self.config.items.items()
                    if v.get("type") == "equipment" and not (v.get("effect") or {}).get("exclusive")
                ]
                result_id = random.choice(equips) if equips else ""
            result_item = self.config.get_item("items", result_id)
            if not result_item:
                yield event.plain_result(f"❌ {item['name']} 暂时无法兑换")
                return
            if not await consume(need):
                yield event.plain_result(f"❌ 兑换需要 {need} 个 {item['name']}")
                return
            await self.pm.add_item(user_id, result_id, 1)
            yield event.plain_result(f"🔄 消耗 {need} 个 {item['name']}，兑换到 {result_item['name']} x1")

        else:
            yield event.plain_result(
                f"❌ {item['name']} 暂时无法在背包中直接使用\n"
                f"(部分物品需要在特定场景使用，如战斗中)"
            )
