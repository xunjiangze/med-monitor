"""认证接口（Owner: A）。

路由前缀：/api/auth
- POST /api/auth/register  用户注册（公开）
- POST /api/auth/login     登录并建立会话（公开）
- POST /api/auth/logout    登出（登录）
- GET  /api/auth/me        当前用户信息（登录）
- PUT  /api/auth/profile   修改本人资料/密码（登录）

会话：Flask 签名 Cookie `med_session`，只信任 session["uid"]，每次请求由 get_current_user() 查库。
密码：werkzeug pbkdf2:sha256 哈希存储，绝不返回 password_hash。
"""
import re
import sqlite3

from flask import Blueprint, session
from werkzeug.security import check_password_hash, generate_password_hash

from .common import (
    ApiError,
    get_current_user,
    get_json_obj,
    login_required,
    now_str,
    ok,
    parse_text,
    require_field,
    write_log,
)
from .db import get_db

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")

USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,20}$")
PASSWORD_MIN, PASSWORD_MAX = 6, 32
USER_COLS = "id, username, real_name, role, phone, created_at"


def user_out(row) -> dict:
    """UserOut 结构（绝不含 password_hash）。"""
    return {
        "id": row["id"],
        "username": row["username"],
        "real_name": row["real_name"],
        "role": row["role"],
        "phone": row["phone"],
        "created_at": row["created_at"],
    }


def _parse_password(value, name: str) -> str:
    """密码不做 strip，仅校验类型与长度 6–32。"""
    if not isinstance(value, str) or len(value) < PASSWORD_MIN or len(value) > PASSWORD_MAX:
        raise ApiError(1001, f"参数 {name} 不合法")
    return value


@auth_bp.post("/register")
def register():
    data = get_json_obj()
    username_raw = require_field(data, "username")
    if not isinstance(username_raw, str):
        raise ApiError(1001, "参数 username 不合法")
    username = username_raw.strip()
    if not USERNAME_RE.fullmatch(username):
        raise ApiError(1001, "用户名格式不合法（3-20 位字母、数字、下划线）")
    password = _parse_password(require_field(data, "password"), "password")
    real_name = parse_text(require_field(data, "real_name"), "real_name", min_len=1, max_len=20)
    phone = parse_text(data.get("phone", ""), "phone", min_len=0, max_len=20)

    db = get_db()
    exists = db.execute(
        "SELECT id FROM users WHERE lower(username) = lower(?)", (username,)
    ).fetchone()
    if exists is not None:
        raise ApiError(1005, "用户名已存在")

    now = now_str()
    try:
        cur = db.execute(
            "INSERT INTO users (username, password_hash, real_name, role, phone, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                username,
                generate_password_hash(password, method="pbkdf2:sha256"),
                real_name,
                "staff",
                phone,
                now,
            ),
        )
        db.commit()
    except sqlite3.IntegrityError:
        db.rollback()
        raise ApiError(1005, "用户名已存在")

    user_id = cur.lastrowid
    write_log("REGISTER", "user", user_id, f"注册用户 {username}", user={"id": user_id, "username": username})
    row = db.execute(f"SELECT {USER_COLS} FROM users WHERE id = ?", (user_id,)).fetchone()
    return ok(user_out(row))


@auth_bp.post("/login")
def login():
    data = get_json_obj()
    username_raw = require_field(data, "username")
    password_raw = require_field(data, "password")
    if not isinstance(username_raw, str):
        raise ApiError(1001, "参数 username 不合法")
    if not isinstance(password_raw, str):
        raise ApiError(1001, "参数 password 不合法")
    username = username_raw.strip()
    password = password_raw
    if not username:
        raise ApiError(1001, "缺少参数 username")
    if not password:
        raise ApiError(1001, "缺少参数 password")

    db = get_db()
    row = db.execute(
        f"SELECT {USER_COLS}, password_hash FROM users WHERE lower(username) = lower(?)",
        (username,),
    ).fetchone()
    if row is None or not check_password_hash(row["password_hash"], password):
        raise ApiError(1006, "用户名或密码错误")

    # 先清空旧会话（防会话固定），再写入新的登录态
    session.clear()
    session["uid"] = row["id"]
    session["username"] = row["username"]
    session["role"] = row["role"]
    session.permanent = True

    write_log("LOGIN", "user", row["id"], "用户登录", user={"id": row["id"], "username": row["username"]})
    return ok(user_out(row))


@auth_bp.post("/logout")
@login_required
def logout():
    user = get_current_user()
    write_log("LOGOUT", "user", user["id"], "用户登出", user=user)
    session.clear()
    return ok(None)


@auth_bp.get("/me")
@login_required
def me():
    return ok(user_out(get_current_user()))


@auth_bp.put("/profile")
@login_required
def update_profile():
    user = get_current_user()
    data = get_json_obj()
    db = get_db()

    set_clauses: list[str] = []
    params: list = []

    if "real_name" in data:
        real_name = parse_text(data["real_name"], "real_name", min_len=1, max_len=20)
        set_clauses.append("real_name = ?")
        params.append(real_name)

    if "phone" in data:
        phone = parse_text(data["phone"], "phone", min_len=0, max_len=20)
        set_clauses.append("phone = ?")
        params.append(phone)

    if "new_password" in data:
        new_password = _parse_password(data["new_password"], "new_password")
        old_password = data.get("old_password")
        row = db.execute("SELECT password_hash FROM users WHERE id = ?", (user["id"],)).fetchone()
        if (
            not isinstance(old_password, str)
            or not old_password
            or row is None
            or not check_password_hash(row["password_hash"], old_password)
        ):
            raise ApiError(1001, "原密码错误")
        set_clauses.append("password_hash = ?")
        params.append(generate_password_hash(new_password, method="pbkdf2:sha256"))

    if not set_clauses:
        raise ApiError(1001, "没有可更新的字段")

    params.append(user["id"])
    db.execute(f"UPDATE users SET {', '.join(set_clauses)} WHERE id = ?", params)
    db.commit()

    write_log("UPDATE_PROFILE", "user", user["id"], "修改个人资料", user=user)
    row = db.execute(f"SELECT {USER_COLS} FROM users WHERE id = ?", (user["id"],)).fetchone()
    return ok(user_out(row))
