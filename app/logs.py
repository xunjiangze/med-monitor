"""操作日志接口（Owner: A）。

路由前缀：/api/logs
- GET /api/logs  操作日志分页查询（管理员；支持 action、username 模糊、start/end 日期闭区间）
"""
import re
from datetime import datetime

from flask import Blueprint, request

from .common import (
    LOG_ACTIONS,
    ApiError,
    admin_required,
    like_pattern,
    ok,
    parse_pagination,
)
from .db import get_db

logs_bp = Blueprint("logs", __name__, url_prefix="/api/logs")

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_LOG_COLS = "id, user_id, username, action, target_type, target_id, detail, ip, created_at"


def _parse_date(name: str) -> str | None:
    """解析 YYYY-MM-DD 查询参数；省略返回 None，格式或日期非法抛 1001。"""
    raw = request.args.get(name)
    if raw is None or raw.strip() == "":
        return None
    raw = raw.strip()
    if not _DATE_RE.match(raw):
        raise ApiError(1001, f"参数 {name} 格式不合法（应为 YYYY-MM-DD）")
    try:
        datetime.strptime(raw, "%Y-%m-%d")
    except ValueError:
        raise ApiError(1001, f"参数 {name} 格式不合法（应为 YYYY-MM-DD）")
    return raw


@logs_bp.get("")
@admin_required
def list_logs():
    page, page_size = parse_pagination()

    action = request.args.get("action", "").strip()
    if action and action not in LOG_ACTIONS:
        raise ApiError(1001, "参数 action 不合法")
    username = request.args.get("username", "").strip()
    start = _parse_date("start")
    end = _parse_date("end")

    conds: list[str] = []
    params: list = []
    if action:
        conds.append("action = ?")
        params.append(action)
    if username:
        conds.append("username LIKE ? ESCAPE '\\'")
        params.append(like_pattern(username))
    if start:
        conds.append("substr(created_at, 1, 10) >= ?")
        params.append(start)
    if end:
        conds.append("substr(created_at, 1, 10) <= ?")
        params.append(end)
    where = (" WHERE " + " AND ".join(conds)) if conds else ""

    db = get_db()
    total = db.execute(f"SELECT COUNT(*) AS c FROM operation_logs{where}", params).fetchone()["c"]
    rows = db.execute(
        f"SELECT {_LOG_COLS} FROM operation_logs{where} ORDER BY id DESC LIMIT ? OFFSET ?",
        params + [page_size, (page - 1) * page_size],
    ).fetchall()
    return ok({"total": total, "items": [dict(r) for r in rows]})
