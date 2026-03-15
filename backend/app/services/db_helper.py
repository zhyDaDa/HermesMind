import os
import time
import json
import hashlib
import pymysql
from typing import Any, Dict, List, Optional, Tuple
from app.services.util_service import get_tz_offset_str

_db_instance: Optional["DBHelper"] = None


class DBHelper:
    def __init__(self, dsn: Dict[str, Any]):
        self.dsn = dsn
        self.conn: Optional[pymysql.connections.Connection] = None
        self.ensure_connection()
        self.ensure_tables()

    def ensure_connection(self):
        retries = 30
        for i in range(retries):
            try:
                self.conn = pymysql.connect(
                    host=self.dsn.get("host", "localhost"),
                    port=int(self.dsn.get("port", 3306)),
                    user=self.dsn["user"],
                    password=self.dsn["password"],
                    database=self.dsn["database"],
                    autocommit=True,
                    cursorclass=pymysql.cursors.DictCursor,
                    charset="utf8mb4",
                    connect_timeout=5,
                    init_command=f"SET time_zone = '{get_tz_offset_str()}'",
                )
                print(f"✓ MySQL connected successfully on attempt {i+1}")
                return
            except Exception as e:
                print(f"MySQL connection attempt {i+1}/{retries} failed: {e}")
                if i < retries - 1:
                    time.sleep(1)
        raise RuntimeError("MySQL connection failed after 30 retries")

    def execute(
        self, sql: str, args: Optional[Tuple[Any, ...]] = None
    ) -> List[Dict[str, Any]]:
        assert self.conn
        try:
            # 确保连接仍然可用，若不可用则自动重连
            try:
                self.conn.ping(reconnect=True)
            except Exception:
                self.ensure_connection()

            with self.conn.cursor() as cur:
                cur.execute(sql, args or ())
                return list(cur.fetchall())  # type: ignore[return-value]
        except pymysql.err.InterfaceError:
            # 发生 InterfaceError 时再重连并重试一次
            self.ensure_connection()
            with self.conn.cursor() as cur:
                cur.execute(sql, args or ())
                return list(cur.fetchall())  # type: ignore[return-value]

    def ensure_tables(self):
        # messages
        self.execute(
            """
            CREATE TABLE IF NOT EXISTS messages (
                id BIGINT PRIMARY KEY AUTO_INCREMENT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                role VARCHAR(16) NOT NULL,
                content TEXT NOT NULL
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
            """
        )
        # tasks
        self.execute(
            """
            CREATE TABLE IF NOT EXISTS tasks (
                id BIGINT PRIMARY KEY AUTO_INCREMENT,
                task_id VARCHAR(64) NOT NULL UNIQUE,
                task_prompt TEXT NOT NULL,
                platform VARCHAR(32) DEFAULT 'wechat',
                sender_id VARCHAR(128) DEFAULT NULL,
                run_year INT NOT NULL,
                run_month INT NOT NULL,
                run_day INT NOT NULL,
                run_hour INT NOT NULL,
                run_minute INT NOT NULL,
                run_at DATETIME NOT NULL,
                status VARCHAR(16) DEFAULT 'pending',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
            """
        )
        task_columns = self.execute("SHOW COLUMNS FROM tasks")
        existing_columns = {str(col.get("Field")) for col in task_columns}
        if "platform" not in existing_columns:
            self.execute(
                "ALTER TABLE tasks ADD COLUMN platform VARCHAR(32) DEFAULT 'wechat'"
            )
        if "sender_id" not in existing_columns:
            self.execute(
                "ALTER TABLE tasks ADD COLUMN sender_id VARCHAR(128) DEFAULT NULL"
            )
        # memory_changes
        self.execute(
            """
            CREATE TABLE IF NOT EXISTS memory_changes (
                id BIGINT PRIMARY KEY AUTO_INCREMENT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                key_name VARCHAR(255) NOT NULL,
                old_value TEXT,
                new_value TEXT,
                reason TEXT
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
            """
        )
        # long_chat
        self.execute(
            """
            CREATE TABLE IF NOT EXISTS long_chat (
                id BIGINT PRIMARY KEY AUTO_INCREMENT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                session_id VARCHAR(64) NOT NULL,
                role VARCHAR(16) NOT NULL,
                content TEXT NOT NULL
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
            """
        )
        # memory_items
        self.execute(
            """
            CREATE TABLE IF NOT EXISTS memory_items (
                id BIGINT PRIMARY KEY AUTO_INCREMENT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                type VARCHAR(64) NOT NULL,
                payload TEXT NOT NULL,
                metadata TEXT
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
            """
        )
        # push_subscriptions
        self.execute(
            """
            CREATE TABLE IF NOT EXISTS push_subscriptions (
                id BIGINT PRIMARY KEY AUTO_INCREMENT,
                client_id VARCHAR(128) NOT NULL,
                platform VARCHAR(32) NOT NULL DEFAULT 'web',
                endpoint TEXT NOT NULL,
                endpoint_hash VARCHAR(64) NOT NULL,
                subscription_json LONGTEXT NOT NULL,
                permission VARCHAR(32) DEFAULT 'default',
                user_agent VARCHAR(1024),
                is_active TINYINT(1) DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                last_seen_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE KEY uniq_push_endpoint_hash (endpoint_hash)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
            """
        )

    # basic ops
    def add_message(self, role: str, content: str):
        self.execute(
            "INSERT INTO messages(role, content) VALUES (%s, %s)",
            (role, content),
        )

    def list_messages(self, limit: int = 100, offset: int = 0):
        return self.execute(
            "SELECT * FROM messages ORDER BY id DESC LIMIT %s OFFSET %s",
            (limit, offset),
        )

    def search_chat_records(self, keyword: str) -> List[Dict[str, Any]]:
        """根据关键词搜索聊天记录。"""
        return self.execute(
            "SELECT * FROM messages WHERE content LIKE %s",
            (f"%{keyword}%",),
        )

    def add_memory_change(
        self,
        key_name: str,
        old_value: Optional[str],
        new_value: str,
        reason: Optional[str],
    ):
        self.execute(
            "INSERT INTO memory_changes(key_name, old_value, new_value, reason) VALUES (%s, %s, %s, %s)",
            (key_name, old_value, new_value, reason),
        )

    def list_memory_changes(self, limit: int = 100, offset: int = 0):
        return self.execute(
            "SELECT * FROM memory_changes ORDER BY id DESC LIMIT %s OFFSET %s",
            (limit, offset),
        )

    def count_memory_changes(self) -> int:
        result = self.execute("SELECT COUNT(*) as cnt FROM memory_changes")
        return result[0]["cnt"] if result else 0

    def delete_memory_changes(self, ids: List[int]) -> int:
        if not ids:
            return 0
        placeholders = ",".join(["%s"] * len(ids))
        self.execute(
            f"DELETE FROM memory_changes WHERE id IN ({placeholders})", tuple(ids)
        )
        return len(ids)

    def delete_messages(self, ids: List[int]) -> int:
        if not ids:
            return 0
        placeholders = ",".join(["%s"] * len(ids))
        self.execute(f"DELETE FROM messages WHERE id IN ({placeholders})", tuple(ids))
        return len(ids)

    def count_messages(self) -> int:
        result = self.execute("SELECT COUNT(*) as cnt FROM messages")
        return result[0]["cnt"] if result else 0

    def has_messages_today(self) -> bool:
        rows = self.execute(
            "SELECT 1 FROM messages WHERE DATE(CONVERT_TZ(created_at, '+00:00', %s))=CURDATE() LIMIT 1",
            (get_tz_offset_str(),),
        )
        return len(rows) > 0

    def add_long_chat(self, session_id: str, role: str, content: str):
        self.execute(
            "INSERT INTO long_chat(session_id, role, content) VALUES (%s, %s, %s)",
            (session_id, role, content),
        )

    def list_long_chat(self, session_id: str, limit: int = 100, offset: int = 0):
        return self.execute(
            "SELECT * FROM long_chat WHERE session_id=%s ORDER BY id DESC LIMIT %s OFFSET %s",
            (session_id, limit, offset),
        )

    # tasks
    def upsert_task(self, task: Dict[str, Any]):
        self.execute(
            """
            INSERT INTO tasks(task_id, task_prompt, platform, sender_id, run_year, run_month, run_day, run_hour, run_minute, run_at, status)
            VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            ON DUPLICATE KEY UPDATE
                task_prompt=VALUES(task_prompt),
                platform=VALUES(platform),
                sender_id=VALUES(sender_id),
                run_year=VALUES(run_year),
                run_month=VALUES(run_month),
                run_day=VALUES(run_day),
                run_hour=VALUES(run_hour),
                run_minute=VALUES(run_minute),
                run_at=VALUES(run_at),
                status=VALUES(status)
            """,
            (
                task["task_id"],
                task["task_prompt"],
                task.get("platform", "wechat"),
                task.get("sender_id"),
                task["run_year"],
                task["run_month"],
                task["run_day"],
                task["run_hour"],
                task["run_minute"],
                task["run_at"],
                task.get("status", "pending"),
            ),
        )

    def update_task_status(self, task_id: str, status: str):
        self.execute(
            "UPDATE tasks SET status=%s WHERE task_id=%s",
            (status, task_id),
        )

    def list_tasks(self) -> List[Dict[str, Any]]:
        rows = self.execute("SELECT * FROM tasks ORDER BY created_at DESC")
        for r in rows:
            if r.get("run_at"):
                r["run_at"] = r["run_at"].isoformat()
        return rows

    def delete_tasks(self, ids: List[str]) -> int:
        if not ids:
            return 0
        placeholders = ",".join(["%s"] * len(ids))
        self.execute(f"DELETE FROM tasks WHERE task_id IN ({placeholders})", tuple(ids))
        return len(ids)

    # push subscriptions
    def upsert_push_subscription(self, payload: Dict[str, Any]):
        subscription = payload.get("subscription") or {}
        endpoint = str(subscription.get("endpoint") or "").strip()
        if not endpoint:
            raise ValueError("subscription endpoint is required")
        endpoint_hash = hashlib.sha256(endpoint.encode("utf-8")).hexdigest()

        self.execute(
            """
            INSERT INTO push_subscriptions(
                client_id, platform, endpoint, endpoint_hash, subscription_json, permission, user_agent, is_active, last_seen_at
            )
            VALUES(%s,%s,%s,%s,%s,%s,%s,1,CURRENT_TIMESTAMP)
            ON DUPLICATE KEY UPDATE
                client_id=VALUES(client_id),
                platform=VALUES(platform),
                subscription_json=VALUES(subscription_json),
                permission=VALUES(permission),
                user_agent=VALUES(user_agent),
                is_active=1,
                last_seen_at=CURRENT_TIMESTAMP
            """,
            (
                payload.get("client_id") or "web-unknown",
                str(payload.get("platform") or "web").lower(),
                endpoint,
                endpoint_hash,
                json.dumps(subscription, ensure_ascii=False),
                str(payload.get("permission") or "default"),
                payload.get("user_agent"),
            ),
        )

    def list_active_push_subscriptions(
        self, platform: str = "web"
    ) -> List[Dict[str, Any]]:
        rows = self.execute(
            """
            SELECT client_id, platform, endpoint, subscription_json, permission, user_agent, updated_at, last_seen_at
            FROM push_subscriptions
            WHERE is_active=1 AND platform=%s
            ORDER BY updated_at DESC
            """,
            (platform.lower(),),
        )
        parsed_rows: List[Dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            raw_json = item.get("subscription_json")
            try:
                item["subscription"] = (
                    raw_json if isinstance(raw_json, dict) else json.loads(raw_json)
                )
            except Exception:
                item["subscription"] = {}
            parsed_rows.append(item)
        return parsed_rows

    def deactivate_push_subscription(self, endpoint: str) -> int:
        self.execute(
            "UPDATE push_subscriptions SET is_active=0 WHERE endpoint=%s",
            (endpoint,),
        )
        return 1


def get_db() -> DBHelper:
    global _db_instance
    if _db_instance is None:
        dsn = {
            "host": os.getenv("DB_HOST", "localhost"),
            "port": int(os.getenv("DB_PORT", "3306")),
            "user": os.getenv("DB_USER", "root"),
            "password": os.getenv("DB_PASSWORD", ""),
            "database": os.getenv("DB_NAME", "myassistant"),
        }
        _db_instance = DBHelper(dsn)
    return _db_instance
