import os
import sqlite3
from pathlib import Path


def get_db_path() -> str:
    default_path = Path("data") / "sqlite.db"
    db_path = os.getenv("SQLITE_PATH", str(default_path))
    return db_path


def ensure_db_parent_dir() -> None:
    db_path = Path(get_db_path())
    db_path.parent.mkdir(parents=True, exist_ok=True)


def get_connection() -> sqlite3.Connection:
    ensure_db_parent_dir()
    conn = sqlite3.connect(get_db_path(), timeout=20, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn

