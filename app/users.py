"""用户管理接口（Owner: A）。

路由前缀：/api/users
- GET    /api/users       用户列表（管理员，分页 + keyword 模糊匹配 username/real_name）
- DELETE /api/users/{id}  删除用户（管理员；不能删自己；告警处理人快照保留、handled_by 置 NULL）
"""
from flask import Blueprint, request

from .common import (
    ApiError,
    admin_required,
    get_current_user,
    like_pattern,
    ok,
    parse_pagination,
    write_log,
)
from .db import get_db

users_bp = Blueprint("users", __name__, url_prefix="/api/users")

USER_COLS = "id, username, real_name, role, phone, created_at"


@users_bp.get("")
@admin_required
def list_users():
    page, page_size = parse_pagination()
    keyword = request.args.get("keyword", "").strip()

    where, params = "", []
    if keyword:
        pattern = like_pattern(keyword)
        where = " WHERE (username LIKE ? ESCAPE '\\' OR real_name LIKE ? ESCAPE '\\')"
        params = [pattern, pattern]

    db = get_db()
    total = db.execute(f"SELECT COUNT(*) AS c FROM users{where}", params).fetchone()["c"]
    rows = db.execute(
        f"SELECT {USER_COLS} FROM users{where} ORDER BY id ASC LIMIT ? OFFSET ?",
        params + [page_size, (page - 1) * page_size],
    ).fetchall()
    return ok({"total": total, "items": [dict(r) for r in rows]})


@users_bp.delete("/<int:user_id>")
@admin_required
def delete_user(user_id: int):
    current = get_current_user()
    db = get_db()
    target = db.execute("SELECT id, username FROM users WHERE id = ?", (user_id,)).fetchone()
    if target is None:
        raise ApiError(1004, "资源不存在")
    if target["id"] == current["id"]:
        raise ApiError(1003, "不能删除当前登录账号")

    # alerts.handled_by 外键 ON DELETE SET NULL，handled_by_name / handle_note / handled_at 保留
    db.execute("DELETE FROM users WHERE id = ?", (user_id,))
    db.commit()
    write_log(
        "DELETE_USER",
        "user",
        user_id,
        f"删除用户 {target['username']}(id={user_id})",
        user=current,
    )
    return ok(None)
