"""
精灵管理指令处理器（异步版本）
- 背包、详情、队伍、进化、改名等
- 所有 PlayerManager 调用均使用 await
"""

from astrbot.api.event import filter, AstrMessageEvent
from astrbot.api import logger

from typing import TYPE_CHECKING, Dict, List

from ..core.encyclopedia import Encyclopedia

if TYPE_CHECKING:
    from ..main import MonsterGamePlugin


LEARN_COST_PER_LEVEL = 10  # 替换技能时每级花费的金币


class MonsterHandlers:
    """精灵管理指令处理器（异步版本）"""

    def __init__(self, plugin: "MonsterGamePlugin"):
        self.plugin = plugin
        self.config = plugin.game_config
        self.pm = plugin.player_manager
        self.encyclopedia = Encyclopedia(self.config)

    def _get_monster_instance_class(self):
        from ..core import MonsterInstance
        return MonsterInstance

    def _make_hp_bar(self, current: int, maximum: int, length: int = 10) -> str:
        """生成HP条"""
        if maximum <= 0:
            return "?" * length

        ratio = current / maximum
        filled = int(ratio * length)
        empty = length - filled

        if ratio > 0.5:
            char = "█"
        elif ratio > 0.2:
            char = "▓"
        else:
            char = "░"

        return char * filled + "·" * empty

    def _get_status_icon(self, status: str) -> str:
        """获取状态图标"""
        icons = {
            "burn": "🔥",
            "paralyze": "⚡",
            "poison": "☠️",
            "sleep": "💤",
            "freeze": "❄️",
        }
        return icons.get(status, "")

    _ITEM_TYPE_ORDER = [
        "capture", "heal", "revive", "stamina", "exp", "evolution", "equipment",
        "buff", "tool", "gift", "material", "special", "subscription",
        "cure_status", "full_restore", "other",
    ]
    _ITEM_TYPE_LABELS = {
        "capture": ("🔮", "捕捉"),
        "heal": ("💊", "治疗"),
        "revive": ("💖", "复活"),
        "stamina": ("⚡", "体力"),
        "exp": ("🍬", "经验"),
        "evolution": ("💎", "进化"),
        "equipment": ("🛡️", "装备"),
        "buff": ("✨", "增益"),
        "tool": ("🔧", "道具"),
        "gift": ("🎁", "礼包"),
        "material": ("🧩", "材料"),
        "special": ("⚗️", "特殊"),
        "subscription": ("🎫", "订阅"),
        "cure_status": ("🧪", "解异常"),
        "full_restore": ("🌟", "全恢复"),
        "other": ("📦", "其他"),
    }

    def _monster_list(self, monsters: List[Dict]) -> List[str]:
        """玩家拥有的全部精灵，「精灵背包」与「精灵详情」共用"""
        lines = [f"🐾 【我的精灵】({len(monsters)}/{self.pm.MAX_MONSTER_CAPACITY})"]
        if not monsters:
            lines.append("  暂无精灵，发送「精灵探索 新手森林」去捕捉吧！")
        else:
            for i, m in enumerate(monsters, 1):
                species = m.get("name", "???")
                nickname = m.get("nickname")
                name = f"{nickname}（{species}）" if nickname and nickname != species else species
                level = m.get("level", 1)
                types = m.get("types", [])
                rarity = m.get("rarity", 3)
                current_hp = m.get("current_hp", 0)
                max_hp = m.get("max_hp", 1)
                is_team = m.get("_is_in_team", False)
                status = m.get("status", "")

                type_icons = ""
                for t in types:
                    type_config = self.config.get_item("types", t)
                    if type_config:
                        type_icons += type_config.get("icon", "")

                team_mark = "⚔️" if is_team else "　"
                stars = "⭐" * min(rarity, 5)
                hp_percent = int(current_hp / max_hp * 100) if max_hp > 0 else 0
                status_icon = self._get_status_icon(status)

                lines.append(f"{team_mark}{i}. {name} Lv.{level} {type_icons} {status_icon}".rstrip())
                lines.append(f"　　HP:{hp_percent}% {stars}")
        return lines

    async def cmd_bag(self, event: AstrMessageEvent, category: str = ""):
        """
        查看精灵背包（一页看全货币、精灵与道具，支持按「精灵」或「物品」筛选）
        指令: 精灵背包 [精灵|物品]
        """
        user_id = event.get_sender_id()

        player = await self.pm.get_player(user_id)
        if not player:
            yield event.plain_result("❌ 你还不是训练师哦，发送「精灵注册」")
            return

        cat = (category or "").strip()
        if cat in ("", "全部", "all"):
            show_monsters, show_items = True, True
        elif cat in ("精灵", "宠物", "monsters"):
            show_monsters, show_items = True, False
        elif cat in ("物品", "道具", "items"):
            show_monsters, show_items = False, True
        else:
            yield event.plain_result("❌ 未知筛选分类，请使用「精灵背包」、「精灵背包 精灵」或「精灵背包 物品」")
            return

        monsters = await self.pm.get_monsters(user_id) if show_monsters else []
        inventory = await self.pm.get_inventory(user_id) if show_items else {}

        items_by_type = {}
        total_item_kinds = 0
        for item_id, count in inventory.items():
            if count <= 0:
                continue
            item = self.config.get_item("items", item_id) or {
                "id": item_id,
                "name": item_id,
                "type": "other",
                "rarity": 1,
            }
            item_type = item.get("type", "other")
            if item_type not in self._ITEM_TYPE_LABELS:
                item_type = "other"
            items_by_type.setdefault(item_type, []).append((item, count))
            total_item_kinds += 1

        lines = [
            "🎒 精灵背包",
            "━━━━━━━━━━━━━━━━━━━━",
            f"💰 金币: {player['coins']}  💎 钻石: {player['diamonds']}",
        ]

        if show_monsters:
            lines += ["", *self._monster_list(monsters)]

        if show_items:
            lines.append("")
            lines.append(f"📦 【我的物品】({total_item_kinds} 种)")
            if not items_by_type:
                lines.append("  暂无物品，发送「精灵商店」看看吧！")
            else:
                for item_type in self._ITEM_TYPE_ORDER:
                    if item_type not in items_by_type:
                        continue
                    icon, type_name = self._ITEM_TYPE_LABELS[item_type]
                    lines.append(f"  {icon} {type_name}：")
                    for item, count in sorted(
                        items_by_type[item_type],
                        key=lambda x: x[0].get("rarity", 1),
                        reverse=True,
                    ):
                        lines.append(f"    • {item['name']} x{count}")

        lines.append("")
        lines.append("━━━━━━━━━━━━━━━━━━━━")
        if show_monsters:
            lines.append("⚔️=出战中 | 精灵详情 <序号|名称|昵称> | 精灵上阵 <序号>")
        if show_items:
            lines.append("💡 精灵使用 <物品名> [精灵序号] | 精灵出售 <物品名> [数量]")
        if show_monsters and show_items:
            lines.append("🔎 可按分类查看：精灵背包 精灵 / 精灵背包 物品")

        yield event.plain_result("\n".join(lines))

    async def cmd_detail(self, event: AstrMessageEvent, target: str = ""):
        """
        不填时列出自己的全部精灵；填序号、名称或昵称查看全部资料（输出一致），还可查道具、技能与首领
        指令: 精灵详情 [序号|名称|昵称]
        """
        user_id = event.get_sender_id()
        target = str(target).strip()
        monsters = await self.pm.get_monsters(user_id)

        if not target and monsters:
            lines = self._monster_list(monsters)
            lines += ["", "━━━━━━━━━━━━━━━━━━━━", "⚔️=出战中 | 发送「精灵详情 <序号|名称|昵称>」查看全部资料"]
            yield event.plain_result("\n".join(lines))
            return
        if not target:
            yield event.plain_result("📦 你还没有精灵\n💡 也可以发送「精灵详情 名称」查询精灵、道具、技能或首领资料")
            return

        try:
            index = int(target)
        except ValueError:
            inventory = await self.pm.get_inventory(user_id)
            yield event.plain_result(self.encyclopedia.describe(target, inventory, monsters))
            return

        if not monsters:
            yield event.plain_result("📦 你还没有精灵")
            return
        if index < 1 or index > len(monsters):
            yield event.plain_result(f"❌ 请输入 1 到 {len(monsters)} 之间的序号，或填写精灵、道具等名称")
            return
        yield event.plain_result(self.encyclopedia.describe_own(monsters, index - 1))

    async def cmd_learn(self, event: AstrMessageEvent, index: int = 0, skill_name: str = "", slot: int = 0):
        """
        查看可学习的技能，学习新技能或替换已有技能
        指令: 精灵学习 <精灵序号> [技能名或编号] [替换位置]
        """
        user_id = event.get_sender_id()
        monsters = await self.pm.get_monsters(user_id)
        if not monsters:
            yield event.plain_result("❌ 你还没有精灵")
            return
        if index < 1 or index > len(monsters):
            yield event.plain_result(
                f"❌ 请输入 1 到 {len(monsters)} 之间的精灵序号\n用法: 精灵学习 <精灵序号> [技能] [替换位置]"
            )
            return

        monster = self._get_monster_instance_class().from_dict(monsters[index - 1], self.config)
        name = monster.get_display_name()
        pool = monster.get_learnable_skills(self.config)
        is_full = len(monster.skills) >= 4
        cost = monster.level * LEARN_COST_PER_LEVEL if is_full else 0

        def label(skill_id: str) -> str:
            skill = self.config.get_item("skills", skill_id) or {"name": skill_id}
            icon = (self.config.get_item("types", skill.get("type", "")) or {}).get("icon", "")
            power = f"威力 {skill['power']}" if skill.get("power") else "辅助"
            return f"{skill.get('name', skill_id)} {icon} {power}".replace("  ", " ")

        current = [f"  {i}. {label(s)}" for i, s in enumerate(monster.skills, 1)]
        if not pool:
            yield event.plain_result(f"📖 {name} 目前没有可学习的技能，升级或进化后再来看看")
            return
        if not skill_name:
            yield event.plain_result("\n".join([
                f"📖 {name} Lv.{monster.level} 可学习的技能：",
                *(f"  {i}. {label(s)}" for i, s in enumerate(pool, 1)),
                "当前技能：", *current, "━━━━━━━━━━━━━━━━━━━━",
                f"💡 精灵学习 {index} <技能> <替换位置>（替换花费 💰{cost}）" if is_full
                else f"💡 精灵学习 {index} <技能>（有空技能槽，免费）",
            ]))
            return

        key = str(skill_name).strip()
        if key.isdecimal() and 1 <= int(key) <= len(pool):
            skill_id = pool[int(key) - 1]
        else:
            skill_id = next((
                s for s in pool if key in (s, (self.config.get_item("skills", s) or {}).get("name"))
            ), "")
        if not skill_id:
            yield event.plain_result(f"❌ {name} 现在不能学习「{key}」，发送「精灵学习 {index}」查看可学习的技能")
            return
        if is_full and not 1 <= slot <= len(monster.skills):
            yield event.plain_result(
                f"🔄 {name} 技能槽已满，请指定要替换的位置：\n" + "\n".join(current)
                + f"\n💡 精灵学习 {index} {key} <1~{len(monster.skills)}>（花费 💰{cost}）"
            )
            return

        if cost and not await self.pm.spend_coins(user_id, cost):
            yield event.plain_result(f"❌ 金币不足，替换技能需要 💰{cost}")
            return
        replaced = monster.skills[slot - 1] if is_full else ""
        monster.learn_skill(skill_id, slot - 1 if is_full else None)
        await self.pm.update_monster(monster)
        new_name = (self.config.get_item("skills", skill_id) or {}).get("name", skill_id)
        old_name = (self.config.get_item("skills", replaced) or {}).get("name", replaced)
        yield event.plain_result(
            f"📖 {name} 学会了 {new_name}！"
            + (f"\n忘记了 {old_name}（之后可以重新学习），花费 💰{cost}" if replaced else "")
        )

    async def cmd_team(self, event: AstrMessageEvent):
        """
        查看当前队伍（最多3只，用于战斗）
        指令: /精灵 队伍
        """
        user_id = event.get_sender_id()

        if not await self.pm.player_exists(user_id):
            yield event.plain_result("❌ 你还不是训练师哦，发送「精灵注册」")
            return

        team = await self.pm.get_team(user_id)
        monsters = await self.pm.get_monsters(user_id)
        
        # 获取不在队伍中的精灵（背包中待命的）
        team_ids = {m.get("instance_id") for m in team}
        bench_monsters = [m for m in monsters if m.get("instance_id") not in team_ids]

        max_team = self.pm.MAX_TEAM_SIZE
        lines = [f"⚔️ 战斗队伍 (最多{max_team}只)", "━━━━━━━━━━━━━━━━━━━━"]
        
        if team:
            for i, m in enumerate(team, 1):
                name = m.get("nickname") or m.get("name", "???")
                level = m.get("level", 1)
                current_hp = m.get("current_hp", 0)
                max_hp = m.get("max_hp", 1)
                status = m.get("status", "")

                hp_bar = self._make_hp_bar(current_hp, max_hp, 8)
                status_icon = self._get_status_icon(status)

                lines.append(f"{i}. {name} Lv.{level} {status_icon}")
                lines.append(f"   HP: {hp_bar} {current_hp}/{max_hp}")
        else:
            lines.append("（空）")
        
        lines.append("")
        lines.append(f"📦 背包待命: {len(bench_monsters)} 只")
        lines.append("━━━━━━━━━━━━━━━━━━━━")
        lines.append("💡 精灵上阵 <背包序号> - 从背包上阵")
        lines.append("💡 精灵下阵 <队伍位置> - 移回背包")
        
        yield event.plain_result("\n".join(lines))

    async def cmd_deploy(self, event: AstrMessageEvent, index: int = 0):
        """
        上阵：从背包选择精灵加入战斗队伍
        指令: /精灵 上阵 <背包序号>
        """
        user_id = event.get_sender_id()

        if not await self.pm.player_exists(user_id):
            yield event.plain_result("❌ 你还不是训练师哦，发送「精灵注册」")
            return

        if index <= 0:
            yield event.plain_result(
                "⚔️ 上阵精灵\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                "用法: 精灵上阵 <背包序号>\n"
                "示例: 精灵上阵 1\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                "💡 先用「精灵背包」查看序号"
            )
            return

        monsters = await self.pm.get_monsters(user_id)
        if not monsters:
            yield event.plain_result("❌ 你没有精灵")
            return

        if index < 1 or index > len(monsters):
            yield event.plain_result(f"❌ 请输入 1 到 {len(monsters)} 之间的序号")
            return

        monster = monsters[index - 1]
        monster_id = monster.get("instance_id")
        monster_name = monster.get("nickname") or monster.get("name", "???")

        # 检查是否已在队伍中
        team = await self.pm.get_team(user_id)
        team_ids = [m.get("instance_id") for m in team]
        
        if monster_id in team_ids:
            yield event.plain_result(f"❌ {monster_name} 已经在队伍中了")
            return

        # 检查队伍是否已满
        max_team = self.pm.MAX_TEAM_SIZE
        if len(team) >= max_team:
            yield event.plain_result(
                f"❌ 队伍已满（{len(team)}/{max_team}）\n"
                f"请先用「精灵下阵 <位置>」移除一只精灵"
            )
            return

        if await self.pm.add_to_team(user_id, monster_id):
            new_pos = len(team) + 1
            yield event.plain_result(
                f"✅ {monster_name} 已上阵！\n"
                f"当前队伍位置: {new_pos}/{max_team}"
            )
        else:
            yield event.plain_result("❌ 上阵失败")

    async def cmd_withdraw(self, event: AstrMessageEvent, position: int = 0):
        """
        下阵：将精灵从战斗队伍移回背包
        指令: /精灵 下阵 <队伍位置>
        """
        user_id = event.get_sender_id()

        if not await self.pm.player_exists(user_id):
            yield event.plain_result("❌ 你还不是训练师哦，发送「精灵注册」")
            return

        team = await self.pm.get_team(user_id)
        
        if not team:
            yield event.plain_result("❌ 队伍是空的，没有可下阵的精灵")
            return

        if position <= 0:
            lines = ["⚔️ 下阵精灵", "━━━━━━━━━━━━━━━━━━━━"]
            for i, m in enumerate(team, 1):
                name = m.get("nickname") or m.get("name", "???")
                level = m.get("level", 1)
                lines.append(f"{i}. {name} Lv.{level}")
            lines.append("━━━━━━━━━━━━━━━━━━━━")
            lines.append("用法: 精灵下阵 <队伍位置>")
            lines.append("示例: 精灵下阵 1")
            yield event.plain_result("\n".join(lines))
            return

        if position < 1 or position > len(team):
            yield event.plain_result(f"❌ 请输入 1 到 {len(team)} 之间的位置")
            return

        # 队伍至少保留1只精灵
        if len(team) <= 1:
            yield event.plain_result("❌ 队伍至少需要保留1只精灵")
            return

        monster = team[position - 1]
        monster_id = monster.get("instance_id")
        monster_name = monster.get("nickname") or monster.get("name", "???")

        if await self.pm.remove_from_team(user_id, monster_id):
            yield event.plain_result(
                f"✅ {monster_name} 已下阵，移回背包\n"
                f"当前队伍: {len(team) - 1}/{self.pm.MAX_TEAM_SIZE}"
            )
        else:
            yield event.plain_result("❌ 下阵失败")



    async def cmd_evolve(self, event: AstrMessageEvent, index: int = 0):
        """
        进化精灵
        指令: /精灵 进化 [序号]
        """
        user_id = event.get_sender_id()
        MonsterInstance = self._get_monster_instance_class()

        monsters = await self.pm.get_monsters(user_id)
        if not monsters:
            yield event.plain_result("❌ 你还没有精灵")
            return

        # 无参数：显示可进化列表
        if index == 0:
            evolvable = []
            for i, m_data in enumerate(monsters, 1):
                monster = MonsterInstance.from_dict(m_data, self.config)
                if monster.can_evolve():
                    evolvable.append((i, monster))

            if not evolvable:
                yield event.plain_result("❌ 目前没有可进化的精灵")
                return

            lines = ["✨ 可进化的精灵", "━━━━━━━━━━━━━━━━━━━━"]
            for idx, monster in evolvable:
                evo_target = self.config.get_item("monsters", monster.evolves_to)
                target_name = evo_target.get("name", "???") if evo_target else "???"
                lines.append(f"{idx}. {monster.get_display_name()} → {target_name}")

            lines.append("━━━━━━━━━━━━━━━━━━━━")
            lines.append("发送「精灵进化 序号」进行进化")
            yield event.plain_result("\n".join(lines))
            return

        # 执行进化
        if index < 1 or index > len(monsters):
            yield event.plain_result(f"❌ 请输入 1 到 {len(monsters)} 之间的序号")
            return

        monster_data = monsters[index - 1]
        monster = MonsterInstance.from_dict(monster_data, self.config)

        if not monster.can_evolve():
            yield event.plain_result(
                f"❌ {monster.get_display_name()} 还不能进化\n"
                + (f"需要达到 Lv.{monster.evolution_level}，使用对应进化石可提前 10 级" if monster.evolves_to else "它没有后续进化")
            )
            return

        old_name = monster.get_display_name()
        evo_target = self.config.get_item("monsters", monster.evolves_to)
        new_name = evo_target.get("name", "???") if evo_target else "???"

        # 执行进化
        old_skills = list(monster.skills)
        evolved = monster.evolve(self.config)
        if not evolved:
            yield event.plain_result("❌ 进化失败，目标精灵数据不存在")
            return

        # 保存
        await self.pm.update_monster(monster)
        learned = [s for s in monster.skills if s not in old_skills and self.config.get_item("skills", s)]

        yield event.plain_result(
            f"🎊 恭喜！\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"{old_name} 进化成了 {monster.get_display_name()}！\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"{monster.get_summary(self.config)}\n💡 发送「精灵学习 {index}」可学习新形态的技能"
            + "".join(f"\n📖 学会了 {self.config.get_item('skills', s).get('name', s)}！" for s in learned)
        )

    async def cmd_rename(self, event: AstrMessageEvent, index: int = 0, new_name: str = ""):
        """
        给精灵起昵称
        指令: /精灵 改名 [序号] [新名字]
        """
        user_id = event.get_sender_id()
        MonsterInstance = self._get_monster_instance_class()

        monsters = await self.pm.get_monsters(user_id)
        if not monsters:
            yield event.plain_result("❌ 你还没有精灵")
            return

        if index < 1 or index > len(monsters):
            yield event.plain_result(
                f"❌ 请输入正确的指令格式：\n"
                f"精灵改名 <序号> <新名字>\n"
                f"例如: 精灵改名 1 小火龙"
            )
            return

        new_name = " ".join(str(new_name).split())
        if not new_name:
            yield event.plain_result("❌ 请输入新的昵称")
            return

        if len(new_name) > 12:
            yield event.plain_result("❌ 昵称最长12个字符")
            return

        if new_name.isdecimal():
            yield event.plain_result("❌ 昵称不能是纯数字，会和背包序号混淆")
            return

        monster_data = monsters[index - 1]
        monster = MonsterInstance.from_dict(monster_data, self.config)
        old_display = monster.get_display_name()

        monster.set_nickname(new_name)
        await self.pm.update_monster(monster)

        yield event.plain_result(f"✅ 已将 {old_display} 改名为 {new_name}")

    async def cmd_release(self, event: AstrMessageEvent, index: int = 0):
        """
        放生精灵
        指令: /精灵 放生 [序号]
        """
        user_id = event.get_sender_id()

        monsters = await self.pm.get_monsters(user_id)
        if not monsters:
            yield event.plain_result("❌ 你还没有精灵")
            return

        if index < 1 or index > len(monsters):
            yield event.plain_result(f"❌ 请输入 1 到 {len(monsters)} 之间的序号")
            return

        monster = monsters[index - 1]
        monster_name = monster.get("nickname") or monster.get("name", "???")
        instance_id = monster.get("instance_id")

        # 检查是否在队伍中
        if monster.get("_is_in_team"):
            yield event.plain_result(
                f"❌ {monster_name} 正在队伍中\n"
                f"请先将它移出队伍：精灵下阵 <队伍位置>"
            )
            return

        # 确认放生
        if await self.pm.release_monster(user_id, instance_id):
            if monster.get("held_item"):
                await self.pm.add_item(user_id, monster["held_item"], 1)
            yield event.plain_result(
                f"👋 {monster_name} 被放归自然了...\n"
                f"希望它能在野外快乐生活"
            )
        else:
            yield event.plain_result("❌ 放生失败")

