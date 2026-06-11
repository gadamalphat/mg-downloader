"""Database initialization and settings helpers."""
import os
from typing import Optional

import aiosqlite

BACKEND_DIR = os.path.dirname(os.path.dirname(__file__))
DB_PATH = os.path.join(BACKEND_DIR, "db.sqlite3")
DEFAULT_DOWNLOAD_PATH = os.path.join(os.path.expanduser("~"), "Videos", "mgtv")
COOKIE_FILE = os.path.join(BACKEND_DIR, "cookies.txt")


async def get_db():
    """Return a database connection."""
    db = await aiosqlite.connect(DB_PATH)
    db.row_factory = aiosqlite.Row
    await db.execute("PRAGMA foreign_keys = ON")
    return db


async def init_db():
    """Initialize database tables and seed default settings."""
    db = await get_db()
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            url TEXT NOT NULL,
            name TEXT,
            schedule_type TEXT DEFAULT 'once',
            cron_expr TEXT,
            quality TEXT DEFAULT '1080',
            status TEXT DEFAULT 'pending',
            enabled INTEGER DEFAULT 1,
            last_run_at TEXT,
            next_run_at TEXT,
            created_at TEXT DEFAULT (datetime('now','localtime')),
            updated_at TEXT DEFAULT (datetime('now','localtime'))
        )
        """
    )
    await ensure_task_columns(db)
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS task_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id INTEGER NOT NULL,
            item_order INTEGER DEFAULT 0,
            item_id TEXT,
            title TEXT,
            url TEXT NOT NULL,
            duration INTEGER DEFAULT 0,
            thumbnail TEXT,
            status TEXT DEFAULT 'pending',
            error_msg TEXT DEFAULT '',
            created_at TEXT DEFAULT (datetime('now','localtime')),
            FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE
        )
        """
    )
    await ensure_task_item_columns(db)
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS downloads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id INTEGER,
            video_id TEXT,
            title TEXT,
            thumbnail TEXT,
            file_path TEXT,
            file_size INTEGER DEFAULT 0,
            quality TEXT,
            status TEXT DEFAULT 'downloading',
            error_msg TEXT,
            downloaded_at TEXT,
            created_at TEXT DEFAULT (datetime('now','localtime')),
            FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE
        )
        """
    )
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT
        )
        """
    )

    defaults = {
        "download_path": DEFAULT_DOWNLOAD_PATH,
        "default_quality": "1080",
        "max_concurrent": "3",
        "cookie_updated_at": "",
    }
    for key, value in defaults.items():
        await db.execute(
            "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
            (key, value),
        )

    await db.commit()
    await db.close()


async def ensure_task_columns(db):
    """Apply backward-compatible task table migrations."""
    cursor = await db.execute("PRAGMA table_info(tasks)")
    columns = {row[1] for row in await cursor.fetchall()}
    extra_columns = {
        "progress_percent": "REAL DEFAULT 0",
        "progress_text": "TEXT DEFAULT ''",
        "current_video": "TEXT DEFAULT ''",
        "total_videos": "INTEGER DEFAULT 0",
        "completed_videos": "INTEGER DEFAULT 0",
        "last_error": "TEXT DEFAULT ''",
        "source_type": "TEXT DEFAULT 'video'",
        "source_title": "TEXT DEFAULT ''",
        "source_url": "TEXT DEFAULT ''",
        "items_total": "INTEGER DEFAULT 0",
        "failed_videos": "INTEGER DEFAULT 0",
        "skipped_videos": "INTEGER DEFAULT 0",
    }
    for column, ddl in extra_columns.items():
        if column not in columns:
            await db.execute(f"ALTER TABLE tasks ADD COLUMN {column} {ddl}")


async def ensure_task_item_columns(db):
    """Apply backward-compatible task_items table migrations."""
    cursor = await db.execute("PRAGMA table_info(task_items)")
    columns = {row[1] for row in await cursor.fetchall()}
    extra_columns = {
        "attempts": "INTEGER DEFAULT 0",
        "quality_used": "TEXT DEFAULT ''",
        "last_error_code": "TEXT DEFAULT ''",
    }
    for column, ddl in extra_columns.items():
        if column not in columns:
            await db.execute(f"ALTER TABLE task_items ADD COLUMN {column} {ddl}")


async def dict_fetchall(cursor):
    """Return rows as a list of dicts."""
    rows = await cursor.fetchall()
    if not rows:
        return []
    columns = [desc[0] for desc in cursor.description]
    return [dict(zip(columns, row)) for row in rows]


async def get_setting_value(key: str, default=None):
    """Read a setting value from the database with an optional fallback."""
    db = await get_db()
    cursor = await db.execute("SELECT value FROM settings WHERE key = ?", (key,))
    row = await cursor.fetchone()
    await db.close()
    return row[0] if row else default


async def get_download_path():
    """Return the configured download path with home expansion applied."""
    raw_path = await get_setting_value("download_path", DEFAULT_DOWNLOAD_PATH)
    return os.path.expanduser(raw_path or DEFAULT_DOWNLOAD_PATH)


def get_task_download_path(base_path: str, task_name: Optional[str] = None) -> str:
    """Return the final download directory for a task."""
    if task_name and task_name.strip():
        return os.path.join(base_path, task_name.strip())
    return base_path


async def get_cookie_file() -> Optional[str]:
    """Return the cookie file path when it exists and is non-empty."""
    if os.path.exists(COOKIE_FILE) and os.path.getsize(COOKIE_FILE) > 0:
        return COOKIE_FILE
    return None
