"""
数据库管理模块
- 使用SQLite存储玩家数据
- 支持异步操作（通过 asyncio.to_thread 包装同步操作）
- 自动建表和迁移
- 线程本地连接池，避免频繁创建/关闭连接
"""

import sqlite3
import json
import asyncio
import threading
from pathlib import Path
from typing import Dict, List, Optional, Any, Tuple
from contextlib import contextmanager
from threading import Lock
from datetime import datetime
from astrbot.api import logger


class ConnectionPool:
    """
    线程本地连接池
    
    每个线程维护自己的数据库连接，避免：
    1. 频繁创建/关闭连接的开销
    2. 多线程共享连接的安全问题
    
    连接会在以下情况下自动关闭：
    - 调用 close_all() 方法
    - Database 实例被销毁时
    """
    
    def __init__(self, db_path: Path, timeout: float = 30.0):
        self.db_path = str(db_path)
        self.timeout = timeout
        self._local = threading.local()
        self._connections: Dict[int, sqlite3.Connection] = {}
        self._lock = Lock()
    
    def get_connection(self) -> sqlite3.Connection:
        """获取当前线程的数据库连接（如果不存在则创建）"""
        thread_id = threading.get_ident()
        
        # 检查当前线程是否已有连接
        conn = getattr(self._local, 'connection', None)
        
        if conn is None:
            # 创建新连接（全程由 Database._lock 保护，允许卸载时跨线程安全关闭）
            conn = sqlite3.connect(self.db_path, timeout=self.timeout, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            # 启用 WAL 模式，提高并发性能
            conn.execute("PRAGMA journal_mode=WAL")
            # 启用外键约束
            conn.execute("PRAGMA foreign_keys=ON")
            
            self._local.connection = conn
            
            # 记录连接以便后续清理
            with self._lock:
                self._connections[thread_id] = conn
            
            logger.debug(f"[ConnectionPool] 为线程 {thread_id} 创建新数据库连接")
        
        return conn
    
    def close_current(self):
        """关闭当前线程的连接"""
        thread_id = threading.get_ident()
        conn = getattr(self._local, 'connection', None)
        
        if conn is not None:
            try:
                conn.close()
            except Exception as e:
                logger.warning(f"[ConnectionPool] 关闭连接时出错: {e}")
            
            self._local.connection = None
            
            with self._lock:
                self._connections.pop(thread_id, None)
            
            logger.debug(f"[ConnectionPool] 已关闭线程 {thread_id} 的数据库连接")
    
    def close_all(self):
        """关闭所有线程的连接（用于程序退出时清理）"""
        with self._lock:
            for thread_id, conn in list(self._connections.items()):
                try:
                    conn.close()
                    logger.debug(f"[ConnectionPool] 已关闭线程 {thread_id} 的数据库连接")
                except Exception as e:
                    logger.warning(f"[ConnectionPool] 关闭线程 {thread_id} 连接时出错: {e}")
            
            self._connections.clear()
        
        # 清理当前线程的本地存储
        self._local.connection = None
        logger.info("[ConnectionPool] 已关闭所有数据库连接")
    
    @property
    def active_connections(self) -> int:
        """返回当前活跃的连接数"""
        with self._lock:
            return len(self._connections)


class Database:
    """
    游戏数据库管理器

    存储内容：
    - 玩家基础信息
    - 玩家拥有的精灵
    - 玩家背包道具
    - 战斗记录/统计
    
    特性：
    - 线程安全的连接池
    - 自动事务管理
    - WAL 模式提高并发性能
    """

    def __init__(self, db_path: Path):
        """
        初始化数据库

        Args:
            db_path: 数据库文件路径
        """
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = Lock()
        
        # 初始化连接池
        self._pool = ConnectionPool(self.db_path)

        # 初始化数据库结构
        self._init_tables()
    
    def close(self):
        """显式关闭数据库连接池（推荐在插件卸载时调用）"""
        if hasattr(self, '_pool'):
            self._pool.close_all()
            logger.info("📦 数据库连接池已关闭")
    
    def __del__(self):
        """析构时关闭所有连接（作为后备，不应依赖此方法）"""
        if hasattr(self, '_pool'):
            self._pool.close_all()


    @contextmanager
    def _get_connection(self):
        """
        获取数据库连接（上下文管理器）
        
        使用连接池复用连接，避免频繁创建/关闭。
        事务在成功时自动提交，异常时自动回滚。
        """
        conn = self._pool.get_connection()
        try:
            yield conn
            conn.commit()
        except Exception as e:
            conn.rollback()
            raise e
        # 注意：不再关闭连接，由连接池管理生命周期



    def _init_tables(self):
        """初始化数据库表结构"""
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()

                # 玩家表
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS players (
                        user_id TEXT PRIMARY KEY,
                        name TEXT NOT NULL,
                        coins INTEGER DEFAULT 1000,
                        diamonds INTEGER DEFAULT 0,
                        stamina INTEGER DEFAULT 100,
                        max_stamina INTEGER DEFAULT 100,
                        level INTEGER DEFAULT 1,
                        exp INTEGER DEFAULT 0,
                        wins INTEGER DEFAULT 0,
                        losses INTEGER DEFAULT 0,
                        team_slots TEXT DEFAULT '[]',
                        titles TEXT DEFAULT '[]',
                        achievements TEXT DEFAULT '[]',
                        settings TEXT DEFAULT '{}',
                        last_stamina_update TEXT,
                        last_daily_reward TEXT,
                        active_buffs TEXT DEFAULT '{}',
                        created_at TEXT,
                        updated_at TEXT
                    )
                ''')

                # 精灵表
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS monsters (
                        instance_id TEXT PRIMARY KEY,
                        owner_id TEXT NOT NULL,
                        data TEXT NOT NULL,
                        is_in_team INTEGER DEFAULT 0,
                        team_position INTEGER DEFAULT -1,
                        created_at TEXT,
                        updated_at TEXT,
                        FOREIGN KEY (owner_id) REFERENCES players(user_id)
                    )
                ''')

                # 背包/道具表
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS inventory (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        owner_id TEXT NOT NULL,
                        item_id TEXT NOT NULL,
                        amount INTEGER DEFAULT 1,
                        FOREIGN KEY (owner_id) REFERENCES players(user_id),
                        UNIQUE(owner_id, item_id)
                    )
                ''')

                # BOSS击杀记录表
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS boss_records (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id TEXT NOT NULL,
                        boss_id TEXT NOT NULL,
                        first_clear INTEGER DEFAULT 0,
                        clear_count INTEGER DEFAULT 0,
                        last_clear_time TEXT,
                        best_time_seconds INTEGER,
                        FOREIGN KEY (user_id) REFERENCES players(user_id),
                        UNIQUE(user_id, boss_id)
                    )
                ''')

                # 创建索引
                cursor.execute('CREATE INDEX IF NOT EXISTS idx_monsters_owner ON monsters(owner_id)')
                cursor.execute('CREATE INDEX IF NOT EXISTS idx_inventory_owner ON inventory(owner_id)')
                cursor.execute('CREATE INDEX IF NOT EXISTS idx_boss_records_user ON boss_records(user_id)')

                # 数据库迁移：为现有数据库添加缺失的列
                self._migrate_database(cursor)

    def _migrate_database(self, cursor):
        """数据库迁移：检查并添加缺失的列"""
        # 检查 players 表是否有 active_buffs 列
        cursor.execute("PRAGMA table_info(players)")
        columns = [row['name'] for row in cursor.fetchall()]
        
        # 添加 active_buffs 列（如果不存在）
        if 'active_buffs' not in columns:
            cursor.execute("ALTER TABLE players ADD COLUMN active_buffs TEXT DEFAULT '{}'")
            logger.info("[精灵世界/DB] 迁移: 添加 active_buffs 列到 players 表")

        
        # 添加 game_state 列（如果不存在）- 用于存储战斗状态
        if 'game_state' not in columns:
            cursor.execute("ALTER TABLE players ADD COLUMN game_state TEXT DEFAULT ''")
            logger.info("[精灵世界/DB] 迁移: 添加 game_state 列到 players 表")

        
        # 添加 game_state_data 列（如果不存在）- 用于存储状态相关数据
        if 'game_state_data' not in columns:
            cursor.execute("ALTER TABLE players ADD COLUMN game_state_data TEXT DEFAULT '{}'")
            logger.info("[精灵世界/DB] 迁移: 添加 game_state_data 列到 players 表")



        # 无尽塔最高层与切磋战绩
        for name, default in (("tower_floor", 0), ("pvp_score", 1000), ("pvp_wins", 0), ("pvp_losses", 0)):
            if name not in columns:
                cursor.execute(f"ALTER TABLE players ADD COLUMN {name} INTEGER DEFAULT {default}")

    # ==================== 玩家操作 ====================

    def player_exists(self, user_id: str) -> bool:
        """检查玩家是否存在"""
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('SELECT 1 FROM players WHERE user_id = ?', (user_id,))
                return cursor.fetchone() is not None

    def create_player(self, user_id: str, name: str) -> Dict:
        """
        创建新玩家

        Args:
            user_id: 用户ID
            name: 用户名

        Returns:
            玩家数据字典
        """
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        player_data = {
            "user_id": user_id,
            "name": name,
            "coins": 1000,
            "diamonds": 0,
            "stamina": 100,
            "max_stamina": 100,
            "level": 1,
            "exp": 0,
            "wins": 0,
            "losses": 0,
            "team_slots": [],
            "titles": [],
            "achievements": [],
            "settings": {},
            "last_stamina_update": now,
            "last_daily_reward": None,
            "created_at": now,
            "updated_at": now,
        }

        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    INSERT INTO players (
                        user_id, name, coins, diamonds, stamina, max_stamina,
                        level, exp, wins, losses, team_slots,
                        titles, achievements, settings, last_stamina_update,
                        last_daily_reward, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    user_id, name, 1000, 0, 100, 100,
                    1, 0, 0, 0, "[]",
                    "[]", "[]", "{}", now,
                    None, now, now
                ))

        return player_data

    def get_player(self, user_id: str) -> Optional[Dict]:
        """获取玩家数据"""
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('SELECT * FROM players WHERE user_id = ?', (user_id,))
                row = cursor.fetchone()

                if row is None:
                    return None

                player = dict(row)
                # 解析JSON字段
                player["team_slots"] = json.loads(player.get("team_slots", "[]"))
                player["titles"] = json.loads(player.get("titles", "[]"))
                player["achievements"] = json.loads(player.get("achievements", "[]"))
                player["settings"] = json.loads(player.get("settings", "{}"))

                return player

    def update_player(self, user_id: str, updates: Dict) -> bool:
        """
        更新玩家数据

        Args:
            user_id: 用户ID
            updates: 要更新的字段字典

        Returns:
            是否成功
        """
        if not updates:
            return True

        # 处理JSON字段
        json_fields = ["team_slots", "titles", "achievements", "settings"]
        processed_updates = {}
        for key, value in updates.items():
            if key in json_fields and not isinstance(value, str):
                processed_updates[key] = json.dumps(value, ensure_ascii=False)
            else:
                processed_updates[key] = value

        processed_updates["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        set_clause = ", ".join([f"{k} = ?" for k in processed_updates.keys()])
        values = list(processed_updates.values()) + [user_id]

        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    f'UPDATE players SET {set_clause} WHERE user_id = ?',
                    values
                )
                return cursor.rowcount > 0

    def add_player_currency(self, user_id: str, coins: int = 0, diamonds: int = 0) -> bool:
        """增加玩家货币"""
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    UPDATE players 
                    SET coins = coins + ?, diamonds = diamonds + ?,
                        updated_at = ?
                    WHERE user_id = ?
                ''', (coins, diamonds, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), user_id))
                return cursor.rowcount > 0

    def spend_player_currency(self, user_id: str, coins: int = 0, diamonds: int = 0) -> bool:
        """原子扣费：余额不足时不扣除并返回 False"""
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    UPDATE players
                    SET coins = coins - ?, diamonds = diamonds - ?, updated_at = ?
                    WHERE user_id = ? AND coins >= ? AND diamonds >= ?
                ''', (coins, diamonds, datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                      user_id, coins, diamonds))
                return cursor.rowcount > 0

    def consume_stamina(self, user_id: str, amount: int) -> bool:
        """
        消耗体力

        Returns:
            是否成功（体力不足返回False）
        """
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                # 先检查体力是否足够
                cursor.execute('SELECT stamina, max_stamina FROM players WHERE user_id = ?', (user_id,))
                row = cursor.fetchone()
                if row is None or row["stamina"] < amount:
                    return False

                now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                cursor.execute('''
                    UPDATE players SET stamina = stamina - ?, updated_at = ?
                    WHERE user_id = ?
                ''', (amount, now, user_id))
                # 满体力期间不累计恢复时间，从本次消耗开始重新计时
                if row["stamina"] >= row["max_stamina"]:
                    cursor.execute(
                        'UPDATE players SET last_stamina_update = ? WHERE user_id = ?', (now, user_id)
                    )
                return True

    def restore_stamina(self, user_id: str, amount: int) -> int:
        """
        恢复体力

        Returns:
            恢复后的体力值
        """
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    UPDATE players 
                    SET stamina = MAX(stamina, MIN(stamina + ?, max_stamina)), updated_at = ?
                    WHERE user_id = ?
                ''', (amount, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), user_id))

                cursor.execute('SELECT stamina FROM players WHERE user_id = ?', (user_id,))
                row = cursor.fetchone()
                return row["stamina"] if row else 0

    def add_player_exp(self, user_id: str, exp: int) -> Dict:
        """
        增加玩家经验

        Returns:
            {"leveled_up": bool, "new_level": int}
        """
        result = {"leveled_up": False, "new_level": 0, "levels": 0}

        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('SELECT level, exp FROM players WHERE user_id = ?', (user_id,))
                row = cursor.fetchone()

                if row is None:
                    return result

                current_level = row["level"]
                current_exp = row["exp"] + exp

                # 简单升级公式: level * 1000
                while current_level < 100:
                    exp_needed = current_level * 1000
                    if current_exp >= exp_needed:
                        current_exp -= exp_needed
                        current_level += 1
                        result["leveled_up"] = True
                        result["levels"] += 1
                    else:
                        break

                result["new_level"] = current_level

                cursor.execute('''
                    UPDATE players SET level = ?, exp = ?, updated_at = ?
                    WHERE user_id = ?
                ''', (current_level, current_exp,
                      datetime.now().strftime("%Y-%m-%d %H:%M:%S"), user_id))

        return result

    def use_daily_quota(self, user_id: str, key: str, limit: int) -> int:
        """占用一次当日次数，返回剩余次数；次数已用完时返回 -1 且不占用"""
        today = datetime.now().strftime("%Y-%m-%d")
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('SELECT settings FROM players WHERE user_id = ?', (user_id,))
                row = cursor.fetchone()
                if row is None:
                    return -1
                settings = json.loads(row["settings"] or "{}")
                daily = settings.get("daily") or {}
                if daily.get("date") != today:
                    daily = {"date": today, "counts": {}}
                used = daily["counts"].get(key, 0)
                if used >= limit:
                    return -1
                daily["counts"][key] = used + 1
                settings["daily"] = daily
                cursor.execute(
                    'UPDATE players SET settings = ? WHERE user_id = ?',
                    (json.dumps(settings, ensure_ascii=False), user_id)
                )
                return limit - used - 1

    def clear_tower_floor(self, user_id: str, floor: int) -> bool:
        """记录通过无尽塔某层；必须恰好是最高层的下一层，避免重复领奖"""
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "UPDATE players SET tower_floor = ? WHERE user_id = ? AND COALESCE(tower_floor, 0) = ?",
                    (floor, user_id, floor - 1)
                )
                return cursor.rowcount > 0

    def record_pvp(self, winner_id: str, loser_id: str, k: int = 32) -> Optional[Tuple[int, int, int]]:
        """按 Elo 规则结算切磋积分，返回 (变动分数, 胜者新积分, 败者新积分)"""
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT user_id, COALESCE(pvp_score, 1000) AS score FROM players WHERE user_id IN (?, ?)",
                    (winner_id, loser_id)
                )
                scores = {row["user_id"]: row["score"] for row in cursor.fetchall()}
                if len(scores) != 2:
                    return None
                expected = 1 / (1 + 10 ** ((scores[loser_id] - scores[winner_id]) / 400))
                delta = max(1, round(k * (1 - expected)))
                win, lose = scores[winner_id] + delta, max(0, scores[loser_id] - delta)
                cursor.execute(
                    "UPDATE players SET pvp_score = ?, pvp_wins = COALESCE(pvp_wins, 0) + 1 WHERE user_id = ?",
                    (win, winner_id)
                )
                cursor.execute(
                    "UPDATE players SET pvp_score = ?, pvp_losses = COALESCE(pvp_losses, 0) + 1 WHERE user_id = ?",
                    (lose, loser_id)
                )
                return delta, win, lose

    def find_players(self, query: str) -> List[Dict]:
        """按用户 ID 或玩家名精确查找"""
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT user_id, name FROM players WHERE user_id = ? OR name = ? LIMIT 5", (query, query)
                )
                return [dict(row) for row in cursor.fetchall()]

    def change_max_stamina(self, user_id: str, delta: int, old_buffs: str, new_buffs: str) -> bool:
        """增减体力上限并同时更新增益记录；增益已被其他操作改动时放弃，避免重复增减"""
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "UPDATE players SET max_stamina = MAX(1, max_stamina + ?), active_buffs = ? "
                    "WHERE user_id = ? AND COALESCE(active_buffs, '{}') = ?",
                    (delta, new_buffs, user_id, old_buffs)
                )
                changed = cursor.rowcount > 0
                if changed:
                    cursor.execute(
                        'UPDATE players SET stamina = MIN(stamina, max_stamina) WHERE user_id = ?', (user_id,)
                    )
                return changed

    def rename_item(self, old_id: str, new_id: str) -> int:
        """道具改名后，把玩家背包中的旧道具并入新道具，返回影响的玩家数"""
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "INSERT INTO inventory (owner_id, item_id, amount) "
                    "SELECT owner_id, ?, amount FROM inventory WHERE item_id = ? "
                    "ON CONFLICT(owner_id, item_id) DO UPDATE SET amount = amount + excluded.amount",
                    (new_id, old_id)
                )
                cursor.execute('DELETE FROM inventory WHERE item_id = ?', (old_id,))
                return cursor.rowcount

    def record_battle_result(self, user_id: str, is_win: bool):
        """记录战斗结果"""
        field = "wins" if is_win else "losses"
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(f'''
                    UPDATE players SET {field} = {field} + 1, updated_at = ?
                    WHERE user_id = ?
                ''', (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), user_id))

    # ==================== 精灵操作 ====================

    def add_monster(self, owner_id: str, monster_data: Dict) -> bool:
        """
        添加精灵到玩家背包

        Args:
            owner_id: 玩家ID
            monster_data: 精灵数据字典（来自MonsterInstance.to_dict()）
        """
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        instance_id = monster_data.get("instance_id")

        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    INSERT INTO monsters 
                    (instance_id, owner_id, data, is_in_team, team_position, created_at, updated_at)
                    VALUES (?, ?, ?, 0, -1, ?, ?)
                ''', (
                    instance_id,
                    owner_id,
                    json.dumps(monster_data, ensure_ascii=False),
                    now, now
                ))
                return True

    def get_player_monsters(self, owner_id: str) -> List[Dict]:
        """获取玩家所有精灵"""
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT data, is_in_team, team_position 
                    FROM monsters 
                    WHERE owner_id = ?
                    ORDER BY is_in_team DESC, team_position ASC, created_at ASC, rowid ASC
                ''', (owner_id,))

                monsters = []
                for row in cursor.fetchall():
                    monster = json.loads(row["data"])
                    monster["_is_in_team"] = bool(row["is_in_team"])
                    monster["_team_position"] = row["team_position"]
                    monsters.append(monster)

                return monsters

    def get_monster(self, instance_id: str) -> Optional[Dict]:
        """获取单个精灵数据"""
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('SELECT data FROM monsters WHERE instance_id = ?', (instance_id,))
                row = cursor.fetchone()

                if row is None:
                    return None

                return json.loads(row["data"])

    def update_monster(self, instance_id: str, monster_data: Dict) -> bool:
        """更新精灵数据"""
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    UPDATE monsters SET data = ?, updated_at = ?
                    WHERE instance_id = ?
                ''', (json.dumps(monster_data, ensure_ascii=False), now, instance_id))
                return cursor.rowcount > 0

    def delete_monster(self, instance_id: str) -> bool:
        """删除精灵（放生）"""
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('DELETE FROM monsters WHERE instance_id = ?', (instance_id,))
                return cursor.rowcount > 0

    def get_player_team(self, owner_id: str) -> List[Dict]:
        """获取玩家队伍精灵"""
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT data, team_position 
                    FROM monsters 
                    WHERE owner_id = ? AND is_in_team = 1
                    ORDER BY team_position ASC
                ''', (owner_id,))

                team = []
                for row in cursor.fetchall():
                    monster = json.loads(row["data"])
                    monster["_team_position"] = row["team_position"]
                    team.append(monster)

                return team

    def set_team(self, owner_id: str, monster_ids: List[str], max_team_size: int = 3) -> bool:
        """
        设置玩家队伍

        Args:
            owner_id: 玩家ID
            monster_ids: 精灵instance_id列表（按队伍顺序）
            max_team_size: 队伍上限
        """
        limit = max(1, int(max_team_size or 3))
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

                # 先清空原队伍
                cursor.execute('''
                    UPDATE monsters SET is_in_team = 0, team_position = -1, updated_at = ?
                    WHERE owner_id = ?
                ''', (now, owner_id))

                # 设置新队伍
                for position, instance_id in enumerate(monster_ids[:limit]):
                    cursor.execute('''
                        UPDATE monsters 
                        SET is_in_team = 1, team_position = ?, updated_at = ?
                        WHERE instance_id = ? AND owner_id = ?
                    ''', (position, now, instance_id, owner_id))

                return True

    def get_player_monster_count(self, owner_id: str) -> int:
        """获取玩家精灵数量"""
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('SELECT COUNT(*) as count FROM monsters WHERE owner_id = ?', (owner_id,))
                row = cursor.fetchone()
                return row["count"] if row else 0

    # ==================== 道具操作 ====================

    def get_inventory(self, owner_id: str) -> Dict[str, int]:
        """获取玩家背包道具"""
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('SELECT item_id, amount FROM inventory WHERE owner_id = ?', (owner_id,))

                inventory = {}
                for row in cursor.fetchall():
                    inventory[row["item_id"]] = row["amount"]

                return inventory

    def add_item(self, owner_id: str, item_id: str, amount: int = 1) -> int:
        """
        添加道具

        Returns:
            添加后的道具数量
        """
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    INSERT INTO inventory (owner_id, item_id, amount)
                    VALUES (?, ?, ?)
                    ON CONFLICT(owner_id, item_id) 
                    DO UPDATE SET amount = amount + ?
                ''', (owner_id, item_id, amount, amount))

                cursor.execute(
                    'SELECT amount FROM inventory WHERE owner_id = ? AND item_id = ?',
                    (owner_id, item_id)
                )
                row = cursor.fetchone()
                return row["amount"] if row else 0

    def consume_item(self, owner_id: str, item_id: str, amount: int = 1) -> bool:
        """
        消耗道具

        Returns:
            是否成功（数量不足返回False）
        """
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()

                # 检查数量
                cursor.execute(
                    'SELECT amount FROM inventory WHERE owner_id = ? AND item_id = ?',
                    (owner_id, item_id)
                )
                row = cursor.fetchone()
                if row is None or row["amount"] < amount:
                    return False

                new_amount = row["amount"] - amount
                if new_amount <= 0:
                    cursor.execute(
                        'DELETE FROM inventory WHERE owner_id = ? AND item_id = ?',
                        (owner_id, item_id)
                    )
                else:
                    cursor.execute(
                        'UPDATE inventory SET amount = ? WHERE owner_id = ? AND item_id = ?',
                        (new_amount, owner_id, item_id)
                    )

                return True

    def set_item_amount(self, owner_id: str, item_id: str, amount: int) -> int:
        """直接设置道具数量（<=0 则删除）"""
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                if amount <= 0:
                    cursor.execute(
                        'DELETE FROM inventory WHERE owner_id = ? AND item_id = ?',
                        (owner_id, item_id)
                    )
                    return 0
                cursor.execute('''
                    INSERT INTO inventory (owner_id, item_id, amount)
                    VALUES (?, ?, ?)
                    ON CONFLICT(owner_id, item_id)
                    DO UPDATE SET amount = ?
                ''', (owner_id, item_id, amount, amount))
                return amount

    def get_item_count(self, owner_id: str, item_id: str) -> int:
        """获取道具数量"""
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    'SELECT amount FROM inventory WHERE owner_id = ? AND item_id = ?',
                    (owner_id, item_id)
                )
                row = cursor.fetchone()
                return row["amount"] if row else 0

    # ==================== BOSS记录 ====================

    def get_boss_record(self, user_id: str, boss_id: str) -> Optional[Dict]:
        """获取BOSS击杀记录"""
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT * FROM boss_records 
                    WHERE user_id = ? AND boss_id = ?
                ''', (user_id, boss_id))
                row = cursor.fetchone()
                return dict(row) if row else None

    def record_boss_clear(self, user_id: str, boss_id: str,
                          time_seconds: int = None) -> Dict:
        """
        记录BOSS通关

        Returns:
            {"is_first_clear": bool, "clear_count": int}
        """
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()

                # 检查是否首次
                cursor.execute('''
                    SELECT first_clear, clear_count, best_time_seconds 
                    FROM boss_records 
                    WHERE user_id = ? AND boss_id = ?
                ''', (user_id, boss_id))
                row = cursor.fetchone()

                if row is None:
                    # 首次击杀
                    cursor.execute('''
                        INSERT INTO boss_records 
                        (user_id, boss_id, first_clear, clear_count, last_clear_time, best_time_seconds)
                        VALUES (?, ?, 1, 1, ?, ?)
                    ''', (user_id, boss_id, now, time_seconds))
                    return {"is_first_clear": True, "clear_count": 1}
                else:
                    # 更新记录
                    new_count = row["clear_count"] + 1
                    best_time = row["best_time_seconds"]
                    if time_seconds and (best_time is None or time_seconds < best_time):
                        best_time = time_seconds

                    cursor.execute('''
                        UPDATE boss_records 
                        SET clear_count = ?, last_clear_time = ?, best_time_seconds = ?
                        WHERE user_id = ? AND boss_id = ?
                    ''', (new_count, now, best_time, user_id, boss_id))

                    return {"is_first_clear": False, "clear_count": new_count}

    def is_boss_first_cleared(self, user_id: str, boss_id: str) -> bool:
        """检查是否已首次通关BOSS"""
        record = self.get_boss_record(user_id, boss_id)
        return record is not None and record.get("first_clear", 0) == 1

    # ==================== 统计查询 ====================

    def get_leaderboard(self, order_by: str = "wins", limit: int = 10) -> List[Dict]:
        """获取排行榜"""
        order_clauses = {
            "wins": "p.wins DESC, p.level DESC",
            "level": "p.level DESC, p.exp DESC",
            "coins": "p.coins DESC, p.level DESC",
            "diamonds": "p.diamonds DESC, p.level DESC",
            "monsters": "monster_count DESC, p.level DESC",
            "tower": "p.tower_floor DESC, p.level ASC",
            "pvp": "p.pvp_score DESC, p.pvp_wins DESC",
        }
        # 没参加过的玩家不上这两个榜
        where = {"tower": "WHERE p.tower_floor > 0", "pvp": "WHERE p.pvp_wins + p.pvp_losses > 0"}.get(order_by, "")
        order_sql = order_clauses.get(order_by, order_clauses["wins"])

        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(f'''
                    SELECT p.user_id, p.name, p.level, p.exp, p.wins, p.losses,
                           p.coins, p.diamonds, p.stamina, p.max_stamina,
                           p.tower_floor, p.pvp_score, p.pvp_wins, p.pvp_losses,
                           (SELECT COUNT(*) FROM monsters WHERE owner_id = p.user_id) AS monster_count
                    FROM players p
                    {where}
                    ORDER BY {order_sql}
                    LIMIT ?
                ''', (limit,))

                return [dict(row) for row in cursor.fetchall()]

    def get_player_boss_records(self, user_id: str) -> List[Dict]:
        """获取玩家全部 BOSS 通关记录"""
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    'SELECT * FROM boss_records WHERE user_id = ? ORDER BY last_clear_time DESC',
                    (user_id,)
                )
                return [dict(row) for row in cursor.fetchall()]

    def delete_boss_record(self, user_id: str, boss_id: str) -> bool:
        """删除单条 BOSS 通关记录"""
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    'DELETE FROM boss_records WHERE user_id = ? AND boss_id = ?',
                    (user_id, boss_id)
                )
                return cursor.rowcount > 0

    def get_total_economy(self) -> Dict[str, int]:
        """获取全服经济与战绩汇总"""
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT COALESCE(SUM(coins), 0) AS total_coins,
                           COALESCE(SUM(diamonds), 0) AS total_diamonds,
                           COALESCE(SUM(wins), 0) AS total_wins,
                           COALESCE(SUM(losses), 0) AS total_losses
                    FROM players
                ''')
                row = cursor.fetchone()
                return dict(row) if row else {
                    "total_coins": 0, "total_diamonds": 0, "total_wins": 0, "total_losses": 0
                }

    def list_players_paginated(
        self,
        page: int = 1,
        page_size: int = 15,
        search: str = "",
        sort_by: str = "level",
        state_filter: str = "",
    ) -> Tuple[List[Dict], int]:
        """分页搜索玩家列表（供 WebUI 管理后台使用）"""
        order_clauses = {
            "level": "p.level DESC, p.exp DESC",
            "wins": "p.wins DESC, p.level DESC",
            "coins": "p.coins DESC, p.level DESC",
            "diamonds": "p.diamonds DESC, p.level DESC",
            "monsters": "monster_count DESC, p.level DESC",
            "created": "p.created_at DESC",
        }
        order_sql = order_clauses.get(sort_by, order_clauses["level"])
        where_parts = []
        params: List[Any] = []
        if search:
            like = f"%{search}%"
            where_parts.append("(p.user_id LIKE ? OR p.name LIKE ?)")
            params.extend([like, like])
        if state_filter == "active":
            where_parts.append("COALESCE(p.game_state, '') != ''")
        elif state_filter == "battling":
            where_parts.append("p.game_state = 'battling'")
        elif state_filter == "idle":
            where_parts.append("COALESCE(p.game_state, '') = ''")

        where_sql = f"WHERE {' AND '.join(where_parts)}" if where_parts else ""
        offset = (max(1, page) - 1) * page_size

        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(f"SELECT COUNT(*) AS cnt FROM players p {where_sql}", params)
                total = cursor.fetchone()["cnt"]
                cursor.execute(f'''
                    SELECT p.user_id, p.name, p.level, p.exp, p.coins, p.diamonds,
                           p.stamina, p.max_stamina, p.wins, p.losses,
                           COALESCE(p.tower_floor, 0) AS tower_floor, p.game_state, p.game_state_data,
                           p.last_daily_reward, p.created_at, p.updated_at,
                           (SELECT COUNT(*) FROM monsters WHERE owner_id = p.user_id) AS monster_count,
                           (SELECT COUNT(*) FROM monsters WHERE owner_id = p.user_id AND is_in_team = 1) AS team_count,
                           (SELECT COALESCE(SUM(amount), 0) FROM inventory WHERE owner_id = p.user_id) AS item_count
                    FROM players p
                    {where_sql}
                    ORDER BY {order_sql}
                    LIMIT ? OFFSET ?
                ''', params + [page_size, offset])
                rows = [dict(row) for row in cursor.fetchall()]
                return rows, total

    def get_active_state_players(self) -> List[Dict]:
        """获取当前处于战斗状态的所有玩家"""
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT user_id, name, level, game_state, game_state_data, updated_at
                    FROM players
                    WHERE COALESCE(game_state, '') != ''
                    ORDER BY updated_at DESC
                ''')
                rows = []
                for row in cursor.fetchall():
                    item = dict(row)
                    try:
                        item["game_state_data"] = json.loads(item.get("game_state_data") or "{}")
                    except Exception:
                        item["game_state_data"] = {}
                    rows.append(item)
                return rows

    def delete_player_cascade(self, user_id: str) -> bool:
        """级联删除玩家及其所有精灵、背包物品和首领通关记录"""
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('DELETE FROM monsters WHERE owner_id = ?', (user_id,))
                cursor.execute('DELETE FROM inventory WHERE owner_id = ?', (user_id,))
                cursor.execute('DELETE FROM boss_records WHERE user_id = ?', (user_id,))
                cursor.execute('DELETE FROM players WHERE user_id = ?', (user_id,))
                return cursor.rowcount > 0

    def broadcast_currency(
        self, coins: int = 0, diamonds: int = 0, exp: int = 0, stamina: int = 0
    ) -> int:
        """全服发放或扣除资源（确保货币/体力不为负）"""
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('SELECT user_id, level, exp FROM players')
                players = cursor.fetchall()
                if not players:
                    return 0
                if coins != 0 or diamonds != 0 or stamina != 0:
                    cursor.execute('''
                        UPDATE players
                        SET coins = MAX(0, coins + ?),
                            diamonds = MAX(0, diamonds + ?),
                            stamina = MIN(max_stamina, MAX(0, stamina + ?)),
                            updated_at = ?
                    ''', (coins, diamonds, stamina, now))
                if stamina < 0:  # 扣体力后从现在开始恢复，否则满体力期间的时间会立刻把它补回来
                    cursor.execute('UPDATE players SET last_stamina_update = ?', (now,))
                if exp != 0:
                    for row in players:
                        lv = int(row["level"])
                        cur_exp = max(0, int(row["exp"]) + exp)
                        while lv < 100:
                            needed = lv * 1000
                            if cur_exp >= needed:
                                cur_exp -= needed
                                lv += 1
                            else:
                                break
                        cursor.execute(
                            'UPDATE players SET level = ?, exp = ?, updated_at = ? WHERE user_id = ?',
                            (lv, cur_exp, now, row["user_id"])
                        )
                return len(players)

    def broadcast_item(self, item_id: str, amount: int) -> int:
        """全服发放指定道具"""
        if amount <= 0:
            return 0
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('SELECT user_id FROM players')
                user_ids = [row["user_id"] for row in cursor.fetchall()]
                for uid in user_ids:
                    cursor.execute('''
                        INSERT INTO inventory (owner_id, item_id, amount)
                        VALUES (?, ?, ?)
                        ON CONFLICT(owner_id, item_id)
                        DO UPDATE SET amount = amount + ?
                    ''', (uid, item_id, amount, amount))
                return len(user_ids)

    def heal_all_monsters_global(self) -> int:
        """全服治疗所有训练师的精灵"""
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        healed = 0
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('SELECT instance_id, data FROM monsters')
                for row in cursor.fetchall():
                    data = json.loads(row["data"])
                    max_hp = data.get("max_hp") or data.get("stats", {}).get("hp", 100)
                    if data.get("current_hp", max_hp) < max_hp or data.get("status"):
                        data["current_hp"] = max_hp
                        data["status"] = None
                        data["status_turns"] = 0
                        cursor.execute(
                            'UPDATE monsters SET data = ?, updated_at = ? WHERE instance_id = ?',
                            (json.dumps(data, ensure_ascii=False), now, row["instance_id"])
                        )
                        healed += 1
        return healed

    def clear_all_game_states(self) -> int:
        """清空所有玩家的战斗状态"""
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    UPDATE players
                    SET game_state = '', game_state_data = '{}', updated_at = ?
                    WHERE COALESCE(game_state, '') != ''
                ''', (now,))
                return cursor.rowcount

    # ==================== 统计操作 ====================

    def get_total_players(self) -> int:
        """获取总玩家数"""
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('SELECT COUNT(*) as count FROM players')
                row = cursor.fetchone()
                return row["count"] if row else 0

    def get_total_monsters(self) -> int:
        """获取总精灵数（所有玩家）"""
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('SELECT COUNT(*) as count FROM monsters')
                row = cursor.fetchone()
                return row["count"] if row else 0

    def get_total_battles(self) -> int:
        """获取总战斗次数（胜场+败场）"""
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('SELECT COALESCE(SUM(wins), 0) + COALESCE(SUM(losses), 0) as total FROM players')
                row = cursor.fetchone()
                return row["total"] if row else 0

    def get_players(self, limit: int = 20, offset: int = 0) -> List[Dict]:
        """获取玩家列表（分页）"""
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT p.user_id, p.name, p.level, p.coins, p.diamonds, 
                           p.stamina, p.wins, p.losses, p.created_at,
                           (SELECT COUNT(*) FROM monsters WHERE owner_id = p.user_id) as monster_count
                    FROM players p
                    ORDER BY p.created_at DESC
                    LIMIT ? OFFSET ?
                ''', (limit, offset))

                players = []
                for row in cursor.fetchall():
                    players.append(dict(row))
                return players

    def delete_player(self, user_id: str) -> bool:
        """删除玩家"""
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('DELETE FROM players WHERE user_id = ?', (user_id,))
                return cursor.rowcount > 0

    def delete_player_monsters(self, user_id: str) -> int:
        """删除玩家所有精灵"""
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('DELETE FROM monsters WHERE owner_id = ?', (user_id,))
                return cursor.rowcount

    # ==================== 游戏状态操作 ====================

    def get_game_state(self, user_id: str) -> tuple:
        """
        获取玩家游戏状态
        
        Returns:
            (state, state_data) - state为状态类型(battling，空闲为空)，state_data为JSON数据
        """
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    'SELECT game_state, game_state_data FROM players WHERE user_id = ?',
                    (user_id,)
                )
                row = cursor.fetchone()
                if row:
                    state = row['game_state'] or ''
                    state_data_str = row['game_state_data'] or '{}'
                    try:
                        state_data = json.loads(state_data_str)
                    except:
                        state_data = {}
                    return state, state_data
                return '', {}

    def set_game_state(self, user_id: str, state: str, state_data: Dict = None) -> bool:
        """
        设置玩家游戏状态
        
        Args:
            user_id: 用户ID
            state: 状态类型 (battling)
            state_data: 状态相关数据
        """
        if state_data is None:
            state_data = {}
        
        with self._lock:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    UPDATE players 
                    SET game_state = ?, game_state_data = ?, updated_at = ?
                    WHERE user_id = ?
                ''', (state, json.dumps(state_data, ensure_ascii=False), 
                      datetime.now().strftime("%Y-%m-%d %H:%M:%S"), user_id))
                return cursor.rowcount > 0


    # ==================== 异步包装方法 ====================
    # 以下方法通过 asyncio.to_thread() 将同步数据库操作放入线程池执行，
    # 避免阻塞事件循环，适用于异步环境（如 AstrBot 插件）。
    # 
    # 使用方式: await db.async_get_player(user_id) 替代 db.get_player(user_id)

    async def async_player_exists(self, user_id: str) -> bool:
        """[异步] 检查玩家是否存在"""
        return await asyncio.to_thread(self.player_exists, user_id)

    async def async_create_player(self, user_id: str, name: str) -> Dict:
        """[异步] 创建新玩家"""
        return await asyncio.to_thread(self.create_player, user_id, name)

    async def async_get_player(self, user_id: str) -> Optional[Dict]:
        """[异步] 获取玩家数据"""
        return await asyncio.to_thread(self.get_player, user_id)

    async def async_update_player(self, user_id: str, updates: Dict) -> bool:
        """[异步] 更新玩家数据"""
        return await asyncio.to_thread(self.update_player, user_id, updates)

    async def async_add_player_currency(self, user_id: str, coins: int = 0, diamonds: int = 0) -> bool:
        """[异步] 增加玩家货币"""
        return await asyncio.to_thread(self.add_player_currency, user_id, coins, diamonds)

    async def async_spend_player_currency(self, user_id: str, coins: int = 0, diamonds: int = 0) -> bool:
        """[异步] 原子扣费"""
        return await asyncio.to_thread(self.spend_player_currency, user_id, coins, diamonds)

    async def async_consume_stamina(self, user_id: str, amount: int) -> bool:
        """[异步] 消耗体力"""
        return await asyncio.to_thread(self.consume_stamina, user_id, amount)

    async def async_restore_stamina(self, user_id: str, amount: int) -> int:
        """[异步] 恢复体力"""
        return await asyncio.to_thread(self.restore_stamina, user_id, amount)

    async def async_add_player_exp(self, user_id: str, exp: int) -> Dict:
        """[异步] 增加玩家经验"""
        return await asyncio.to_thread(self.add_player_exp, user_id, exp)

    async def async_use_daily_quota(self, user_id: str, key: str, limit: int) -> int:
        """[异步] 占用一次当日次数"""
        return await asyncio.to_thread(self.use_daily_quota, user_id, key, limit)

    async def async_clear_tower_floor(self, user_id: str, floor: int) -> bool:
        """[异步] 记录通过无尽塔某层"""
        return await asyncio.to_thread(self.clear_tower_floor, user_id, floor)

    async def async_record_pvp(self, winner_id: str, loser_id: str) -> Optional[Tuple[int, int, int]]:
        """[异步] 结算切磋积分"""
        return await asyncio.to_thread(self.record_pvp, winner_id, loser_id)

    async def async_find_players(self, query: str) -> List[Dict]:
        """[异步] 按 ID 或名字查找玩家"""
        return await asyncio.to_thread(self.find_players, query)

    async def async_change_max_stamina(self, user_id: str, delta: int, old_buffs: str, new_buffs: str) -> bool:
        """[异步] 增减体力上限"""
        return await asyncio.to_thread(self.change_max_stamina, user_id, delta, old_buffs, new_buffs)

    async def async_record_battle_result(self, user_id: str, is_win: bool):
        """[异步] 记录战斗结果"""
        return await asyncio.to_thread(self.record_battle_result, user_id, is_win)

    async def async_add_monster(self, owner_id: str, monster_data: Dict) -> bool:
        """[异步] 添加精灵到玩家背包"""
        return await asyncio.to_thread(self.add_monster, owner_id, monster_data)

    async def async_get_player_monsters(self, owner_id: str) -> List[Dict]:
        """[异步] 获取玩家所有精灵"""
        return await asyncio.to_thread(self.get_player_monsters, owner_id)

    async def async_get_monster(self, instance_id: str) -> Optional[Dict]:
        """[异步] 获取单个精灵数据"""
        return await asyncio.to_thread(self.get_monster, instance_id)

    async def async_update_monster(self, instance_id: str, monster_data: Dict) -> bool:
        """[异步] 更新精灵数据"""
        return await asyncio.to_thread(self.update_monster, instance_id, monster_data)

    async def async_delete_monster(self, instance_id: str) -> bool:
        """[异步] 删除精灵（放生）"""
        return await asyncio.to_thread(self.delete_monster, instance_id)

    async def async_get_player_team(self, owner_id: str) -> List[Dict]:
        """[异步] 获取玩家队伍精灵"""
        return await asyncio.to_thread(self.get_player_team, owner_id)

    async def async_set_team(self, owner_id: str, monster_ids: List[str], max_team_size: int = 3) -> bool:
        """[异步] 设置玩家队伍"""
        return await asyncio.to_thread(self.set_team, owner_id, monster_ids, max_team_size)

    async def async_get_player_monster_count(self, owner_id: str) -> int:
        """[异步] 获取玩家精灵数量"""
        return await asyncio.to_thread(self.get_player_monster_count, owner_id)

    async def async_get_inventory(self, owner_id: str) -> Dict[str, int]:
        """[异步] 获取玩家背包道具"""
        return await asyncio.to_thread(self.get_inventory, owner_id)

    async def async_add_item(self, owner_id: str, item_id: str, amount: int = 1) -> int:
        """[异步] 添加道具"""
        return await asyncio.to_thread(self.add_item, owner_id, item_id, amount)

    async def async_consume_item(self, owner_id: str, item_id: str, amount: int = 1) -> bool:
        """[异步] 消耗道具"""
        return await asyncio.to_thread(self.consume_item, owner_id, item_id, amount)

    async def async_get_item_count(self, owner_id: str, item_id: str) -> int:
        """[异步] 获取道具数量"""
        return await asyncio.to_thread(self.get_item_count, owner_id, item_id)

    async def async_get_boss_record(self, user_id: str, boss_id: str) -> Optional[Dict]:
        """[异步] 获取BOSS击杀记录"""
        return await asyncio.to_thread(self.get_boss_record, user_id, boss_id)

    async def async_record_boss_clear(self, user_id: str, boss_id: str, time_seconds: int = None) -> Dict:
        """[异步] 记录BOSS通关"""
        return await asyncio.to_thread(self.record_boss_clear, user_id, boss_id, time_seconds)

    async def async_is_boss_first_cleared(self, user_id: str, boss_id: str) -> bool:
        """[异步] 检查是否已首次通关BOSS"""
        return await asyncio.to_thread(self.is_boss_first_cleared, user_id, boss_id)

    async def async_get_leaderboard(self, order_by: str = "wins", limit: int = 10) -> List[Dict]:
        """[异步] 获取排行榜"""
        return await asyncio.to_thread(self.get_leaderboard, order_by, limit)

    async def async_get_total_players(self) -> int:
        """[异步] 获取总玩家数"""
        return await asyncio.to_thread(self.get_total_players)

    async def async_get_total_monsters(self) -> int:
        """[异步] 获取总精灵数"""
        return await asyncio.to_thread(self.get_total_monsters)

    async def async_get_total_battles(self) -> int:
        """[异步] 获取总战斗次数"""
        return await asyncio.to_thread(self.get_total_battles)

    async def async_get_players(self, limit: int = 20, offset: int = 0) -> List[Dict]:
        """[异步] 获取玩家列表（分页）"""
        return await asyncio.to_thread(self.get_players, limit, offset)

    async def async_delete_player(self, user_id: str) -> bool:
        """[异步] 删除玩家"""
        return await asyncio.to_thread(self.delete_player, user_id)

    async def async_delete_player_monsters(self, user_id: str) -> int:
        """[异步] 删除玩家所有精灵"""
        return await asyncio.to_thread(self.delete_player_monsters, user_id)

    async def async_get_game_state(self, user_id: str) -> Tuple[str, Dict]:
        """[异步] 获取玩家游戏状态"""
        return await asyncio.to_thread(self.get_game_state, user_id)

    async def async_set_game_state(self, user_id: str, state: str, state_data: Dict = None) -> bool:
        """[异步] 设置玩家游戏状态"""
        return await asyncio.to_thread(self.set_game_state, user_id, state, state_data)

    async def async_clear_game_state(self, user_id: str) -> bool:
        """[异步] 清除玩家游戏状态"""
        return await asyncio.to_thread(self.clear_game_state, user_id)

    async def async_set_item_amount(self, owner_id: str, item_id: str, amount: int) -> int:
        return await asyncio.to_thread(self.set_item_amount, owner_id, item_id, amount)

    async def async_get_player_boss_records(self, user_id: str) -> List[Dict]:
        return await asyncio.to_thread(self.get_player_boss_records, user_id)

    async def async_delete_boss_record(self, user_id: str, boss_id: str) -> bool:
        return await asyncio.to_thread(self.delete_boss_record, user_id, boss_id)

    async def async_get_total_economy(self) -> Dict[str, int]:
        return await asyncio.to_thread(self.get_total_economy)

    async def async_list_players_paginated(
        self,
        page: int = 1,
        page_size: int = 15,
        search: str = "",
        sort_by: str = "level",
        state_filter: str = "",
    ) -> Tuple[List[Dict], int]:
        return await asyncio.to_thread(
            self.list_players_paginated, page, page_size, search, sort_by, state_filter
        )

    async def async_get_active_state_players(self) -> List[Dict]:
        return await asyncio.to_thread(self.get_active_state_players)

    async def async_delete_player_cascade(self, user_id: str) -> bool:
        return await asyncio.to_thread(self.delete_player_cascade, user_id)

    async def async_broadcast_currency(
        self, coins: int = 0, diamonds: int = 0, exp: int = 0, stamina: int = 0
    ) -> int:
        return await asyncio.to_thread(self.broadcast_currency, coins, diamonds, exp, stamina)

    async def async_broadcast_item(self, item_id: str, amount: int) -> int:
        return await asyncio.to_thread(self.broadcast_item, item_id, amount)

    async def async_heal_all_monsters_global(self) -> int:
        return await asyncio.to_thread(self.heal_all_monsters_global)

    async def async_clear_all_game_states(self) -> int:
        return await asyncio.to_thread(self.clear_all_game_states)

    # ==================== 同步便捷方法 ====================

    def clear_game_state(self, user_id: str) -> bool:
        """清除玩家游戏状态"""
        return self.set_game_state(user_id, '', {})

