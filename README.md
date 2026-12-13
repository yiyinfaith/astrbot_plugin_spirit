# 精灵对战（astrbot_plugin_spirit）

<img src="https://raw.githubusercontent.com/yiyinfaith/astrbot_plugin_spirit/main/logo.png" width="96" alt="精灵对战 Logo" />

面向 AstrBot v4.30+ 的精灵养成、迷雾地图探索与回合制对战游戏插件。全指令统一采用 **「精灵」** 前缀避免冲突，移除独立 Web 端口与聊天管理员指令，内置与 AstrBot 原生面板风格一致的 **WebUI 管理控制台**。

---

## 安装

1. 在 AstrBot 管理面板「插件市场」搜索或通过仓库链接安装：`https://github.com/yiyinfaith/astrbot_plugin_spirit`
2. 也可将本仓库放入 AstrBot 的 `data/plugins/astrbot_plugin_spirit` 目录后重载插件。
3. 玩家数据与可编辑 JSON 配置统一持久化在 `data/plugin_data/astrbot_plugin_spirit/`（SQLite WAL 数据库 `game.db`）。

---

## 指令速查

> 所有指令统一以 **「精灵」** 开头，无指令组嵌套；`<参数>` 为必填，`[参数]` 为可选。

### 基础指令
| 指令 | 说明 |
| --- | --- |
| `精灵帮助`（别名 `精灵菜单`、`精灵指令`） | 返回一张包含全部指令与说明的帮助图片 |
| `精灵注册` | 注册成为训练师并选择初始伙伴（烈焰龙 / 水灵精 / 青叶狐） |
| `精灵状态` | 查看等级、金币、钻石、体力、队伍与战绩 |
| `精灵签到` | 每日签到领取随机金币、经验与体力补给 |
| `精灵治疗` | 消耗金币恢复全部精灵 HP 并解除异常状态 |
| `精灵排行 [胜场\|等级\|金币\|钻石\|精灵]`（别名 `精灵排行榜`） | 查看全服五维度排行榜 |

### 精灵与背包
| 指令 | 说明 |
| --- | --- |
| `精灵背包 [精灵\|物品]` | 一页看全金币、钻石、持有的全部精灵与分组道具（支持按 `精灵` 或 `物品` 筛选；内容较多时在 QQ 自动以合并转发一次发完） |
| `精灵详情 <序号\|名称>` | 填背包序号查看自己精灵的个体值、性格、技能与进化条件；填名称查询精灵图鉴、道具、技能或首领资料（支持部分名称） |
| `精灵队伍` | 查看当前出战队伍与背包待命数量 |
| `精灵上阵 <背包序号>` | 将指定精灵加入出战队伍 |
| `精灵下阵 <队伍位置>` | 将指定位置精灵移回背包（至少保留 1 只） |
| `精灵进化 [序号]` | 不填序号查看可进化列表；填序号执行进化 |
| `精灵改名 <序号> <新昵称>` | 为精灵设置自定义昵称（最长 12 字） |
| `精灵放生 <序号>` | 放生背包中的非出战精灵（不可逆） |

### 冒险与探索
| 指令 | 说明 |
| --- | --- |
| `精灵区域` | 查看全部可探索区域、等级范围、体力消耗与解锁条件 |
| `精灵探索 [区域名]` | 进入区域生成迷雾探索地图；已在探索中时发送可重看当前地图 |
| `<全局前缀>A1` ~ `H8` | 探索中移动到指定坐标（如 `/A1`、`/B2`，正则注册，仅探索中且带全局前缀时生效） |
| `精灵地图` | 查看当前探索地图图片 |
| `精灵战斗` | 消耗体力发起一次快速野外遭遇战 |
| `精灵退出` | 战斗中退出当前战斗（探索中遇敌则回到地图）；不在战斗中时结算并离开探索地图 |

### 战斗内指令
| 指令 | 说明 |
| --- | --- |
| `精灵技能 <1~4>` | 释放当前出战精灵对应序号的技能 |
| `精灵捕捉 [精灵球名]` | 不填球名查看目标血量与可用精灵球；填球名投球捕捉 |
| `精灵道具 [物品名]` | 不填物品名查看可用战斗药水；填物品名在战斗中使用 |
| `精灵切换 [序号]` | 不填序号查看可切换精灵；填序号切换出战精灵 |

### 商店与物品使用
| 指令 | 说明 |
| --- | --- |
| `精灵商店 [分类]` | 查看商店商品（分类：精灵球/药水/进化石/体力/经验/增益/道具/礼包） |
| `精灵购买 <物品名> [数量]` | 消耗金币或钻石购买商品 |
| `精灵出售 <物品名> [数量]` | 将可出售物品换取金币 |
| `精灵使用 <物品名> [精灵序号]` | 使用药水、体力药、经验糖果、礼包、增益或特殊药剂 |

---

## 管理面板（WebUI）

管理功能已全面内嵌至 AstrBot 原生插件面板，**不再开放独立端口，也不再提供聊天管理员指令**：

- **入口**：AstrBot 管理面板 → 插件管理 → **精灵对战** → **精灵管理**（页面路径 `/plugin-view/astrbot_plugin_spirit/dashboard`）
- **支持板块**：
  - **总览**：玩家/精灵/战斗/货币指标、配置统计、活跃探索与战斗监控（支持一键脱困）、胜场与等级 Top 5
  - **玩家管理**：搜索/状态筛选/多维排序/分页、新建与编辑玩家、快捷调资源、级联删除，以及二级子页管理 **精灵背包（发放/编辑/上阵下阵/一键治疗/移除）**、**道具背包** 与 **首领通关记录**
  - **精灵图鉴 / 技能库 / 区域与首领 / 商店与道具**：全量配置可视化增删改查，保存即热生效
  - **世界设定**：可视化编辑性格成长、属性克制、动态天气与捕捉公式参数
  - **排行榜**：胜场、等级、金币、钻石、精灵收集五榜实时查看
  - **全服与运维**：全服发放/扣除资源、全服发道具、全服治疗精灵、清空活跃状态、热重载、同步默认新增设定与按分类重置默认配置

---

## 配置说明

在 AstrBot 插件配置页按板块分组配置（填错类型或超范围会自动兜底）：

| 分组 | 配置项 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `game_settings` | `stamina_recovery_minutes` | `5` | 体力恢复间隔（分钟/点） |
| `game_settings` | `max_stamina` | `100` | 默认最大体力值 |
| `game_settings` | `max_team_size` | `3` | 出战队伍上限（1~6） |
| `game_settings` | `max_monster_capacity` | `100` | 精灵背包上限 |
| `game_settings` | `heal_cost` | `100` | 「精灵治疗」消耗金币 |
| `game_settings` | `battle_stamina_cost` | `5` | 「精灵战斗」消耗体力 |
| `daily_reward` | `enabled` / `coins_min`~`max` / `exp_min`~`max` / `stamina_reward` | `true` / `100~300` / `20~50` / `30` | 每日签到开关与奖励区间 |
| `battle_settings` | `battle_timeout` / `explore_timeout` | `180` / `300` | 战斗与探索超时秒数 |
| `battle_settings` | `exp_multiplier` / `coin_multiplier` / `catch_rate_multiplier` | `1.0` | 经验、金币与捕捉率倍率 |
| `map_settings` | `default_map_size` / `fog_of_war` | `medium` / `true` | 默认地图尺寸与探索迷雾 |
| `map_settings` | `monster_encounter_rate` / `treasure_rate` / `rare_encounter_rate` | `30` / `15` / `5` | 地图各类事件默认占比（%） |
| `debug` | `enabled` / `show_damage_details` / `show_hidden_cells` / `auto_win` | `false` | 调试日志、伤害明细、透视与秒杀开关 |

---

## 交流与反馈

使用问题、Bug 反馈和功能建议欢迎加群交流：

<table>
  <thead>
    <tr><th>吟枢苑✨吟窝（插件反馈群）</th></tr>
  </thead>
  <tbody>
    <tr><td align="center">群号：1059351824</td></tr>
    <tr><td align="center"><img src="https://raw.githubusercontent.com/yiyinfaith/astrbot_plugin_spirit/main/assets/qq-group-chat.jpg" width="260" alt="吟枢苑插件反馈群二维码"></td></tr>
  </tbody>
</table>

---

## 参考与许可

- 本项目基于 [DITF16/astrbot_plugin_elves_world](https://github.com/DITF16/astrbot_plugin_elves_world) 进行二次开发与重构，详尽的第三方声明见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
- 遵循 **GNU Affero General Public License v3.0 (AGPL-3.0)** 开源协议，详见 [LICENSE](LICENSE)。
