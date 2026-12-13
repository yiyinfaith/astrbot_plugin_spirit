# 精灵世界（astrbot_plugin_spirit）

<img src="https://raw.githubusercontent.com/yiyinfaith/astrbot_plugin_spirit/main/logo.png" width="96" alt="精灵世界 Logo" />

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
| `精灵帮助`（别名 `精灵菜单`、`精灵指令`） | 查看全部指令与游戏内快捷操作 |
| `精灵注册` | 注册成为训练师并选择初始伙伴（烈焰龙 / 水灵精 / 青叶狐） |
| `精灵状态`（别名 `精灵我`、`精灵信息`） | 查看等级、金币、钻石、体力、队伍与战绩 |
| `精灵签到` | 每日签到领取随机金币、经验与体力补给 |
| `精灵治疗` | 消耗金币恢复全部精灵 HP 并解除异常状态 |
| `精灵排行 [胜场\|等级\|金币\|钻石\|精灵]`（别名 `精灵排行榜`） | 查看全服五维度排行榜 |

### 精灵管理
| 指令 | 说明 |
| --- | --- |
| `精灵背包` | 查看持有的全部精灵列表与序号 |
| `精灵详情 <序号>` | 查看精灵个体值、性格、属性、技能与进化条件 |
| `精灵队伍` | 查看当前出战队伍与背包待命数量 |
| `精灵上阵 <背包序号>` | 将指定精灵加入出战队伍 |
| `精灵下阵 <队伍位置>` | 将指定位置精灵移回背包（至少保留 1 只） |
| `精灵进化 [序号]` | 不填序号查看可进化列表；填序号执行进化 |
| `精灵改名 <序号> <新昵称>` | 为精灵设置自定义昵称（最长 12 字） |
| `精灵放生 <序号>` | 放生背包中的非出战精灵（不可逆） |

### 冒险与战斗
| 指令 | 说明 |
| --- | --- |
| `精灵区域` | 查看全部可探索区域、等级范围、体力消耗与解锁条件 |
| `精灵探索 [区域名]` | 进入区域生成迷雾探索地图；已在探索中时发送可重看当前地图 |
| `精灵地图` | 查看当前探索地图图片 |
| `精灵战斗` | 消耗体力发起一次快速野外遭遇战 |
| `精灵离开` | 结算离开当前探索地图，或安全退出当前战斗 |

### 商店与物品
| 指令 | 说明 |
| --- | --- |
| `精灵商店 [分类]` | 查看商店商品（分类：精灵球/药水/进化石/体力/经验/增益/道具/礼包） |
| `精灵购买 <物品名> [数量]` | 消耗金币或钻石购买商品 |
| `精灵出售 <物品名> [数量]` | 将可出售物品换取金币 |
| `精灵物品` | 分类查看背包中的所有道具 |
| `精灵使用 <物品名> [精灵序号]` | 使用药水、体力药、经验糖果、礼包、增益或特殊药剂 |

### 探索与战斗内快捷操作
进入探索或战斗状态后，使用 **游戏内操作前缀**（默认 `。`，可在插件配置中修改）发送快捷指令，不影响正常聊天：

- **探索中**：`。A1` / `。B2` 移动到对应坐标，`。地图` 重看地图，`。离开` 结算退出
- **战斗中**：`。1`~`。4` 释放对应技能，`。捕捉 [精灵球名]` 捕捉野生精灵，`。用 [物品名]` 使用战斗道具，`。换 <序号>` 切换出战精灵，`。逃跑` 尝试逃离

---

## 管理面板（WebUI）

管理功能已全面内嵌至 AstrBot 原生插件面板，**不再开放独立端口，也不再提供聊天管理员指令**：

- **入口**：AstrBot 管理面板 → 插件管理 → **精灵世界** → **精灵管理**（页面路径 `/plugin-view/astrbot_plugin_spirit/dashboard`）
- **支持板块**：
  - **总览**：训练师/精灵/战斗/货币指标、配置统计、活跃探索与战斗监控（支持一键脱困）、胜场与等级 Top 5
  - **训练师管理**：搜索/状态筛选/多维排序/分页、新建与编辑训练师、快捷调资源、级联删除，以及二级子页管理 **精灵背包（发放/编辑/上阵下阵/一键治疗/移除）**、**道具背包** 与 **首领通关记录**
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
| `map_settings` | `game_action_prefix` | `。` | 探索/战斗内快捷操作前缀 |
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
