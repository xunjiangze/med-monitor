"""数据库连接与初始化（Owner: A）。

- get_db()   取当前请求（或应用上下文）复用的连接，row_factory = sqlite3.Row，
             每次新建连接后立即执行 PRAGMA foreign_keys = ON（保证级联删除生效）。
- close_db() 请求/应用上下文结束时关闭连接，由 create_app 注册到 teardown_appcontext。
- init_db()  执行 app/schema.sql 整个建表脚本（幂等，CREATE TABLE IF NOT EXISTS）。
"""
import sqlite3
from pathlib import Path

from flask import current_app, g

_SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"


def get_db() -> sqlite3.Connection:
    """返回当前上下文内的数据库连接（flask.g 缓存），按需创建。"""
    if "db" not in g:
        db_path = current_app.config["DB_PATH"]
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(db_path), timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        g.db = conn
    return g.db


def close_db(exc=None) -> None:
    """关闭当前上下文内的数据库连接（可重复调用）。"""
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db() -> None:
    """执行建表脚本（需在 Flask 应用上下文中调用）。"""
    db = get_db()
    sql = _SCHEMA_PATH.read_text(encoding="utf-8")
    db.executescript(sql)
    db.commit()
