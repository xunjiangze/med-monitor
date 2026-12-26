"""公共工具：统一响应、错误码、认证装饰器、操作日志、指标常量（Owner: A）。

约定（与《任务说明手册》§5 一致，其他模块只读引用，不要另写一套）：

- 响应包：成功 `{"code": 0, "message": "ok", "data": ...}`，HTTP 200；
  失败 `{"code": <错误码>, "message": "...", "data": null}`，HTTP 状态由 ERROR_HTTP 决定。
  路由里请用 `ok(...)` / `api_error(...)`，或直接 `raise ApiError(code, msg)`（由全局处理器转换），
  禁止手写 `jsonify({"code": ...})`。

- 认证：Flask 签名 Cookie Session，只信任 `session["uid"]`；`get_current_user()` 每次按 uid 查库，
  用户被删后自动失效。路由装饰器：`@login_required`、`@admin_required`、`@device_required`。

- 日志：`write_log(action, target_type, target_id, detail, user=None)`，
  action 只能用 LOG_ACTIONS 中枚举；注册时显式传新用户 dict（含 id、username）。

- 请求体：`data = get_json_obj()`，空请求体返回 {}，非法 JSON 抛 1010，非对象抛 1001。

- 分页：`page, page_size = parse_pagination()`（越界/非法统一 1001 分页参数不合法）。
"""
from __future__ import annotations

import hmac
from datetime import datetime
from functools import wraps
from typing import Any

from flask import g, jsonify, request, session

import config
from .db import get_db

# ---------------------------------------------------------------------------
# 错误码与 HTTP 状态映射（§5.1）
# ---------------------------------------------------------------------------
ERROR_HTTP = {
    0: 200,
    1001: 400,
    1002: 401,
    1003: 403,
    1004: 404,
    1005: 409,
    1006: 401,
    1010: 400,
    1500: 500,
}

DEFAULT_ERROR_MESSAGES = {
    1001: "参数错误",
    1002: "未登录或会话已失效",
    1003: "无权限执行该操作",
    1004: "资源不存在",
    1005: "资源冲突",
    1006: "用户名或密码错误",
    1010: "JSON 请求体解析失败",
    1500: "服务器内部错误",
}

# ---------------------------------------------------------------------------
# 业务常量（§5.5 / §5.3）
# ---------------------------------------------------------------------------
METRICS = {
    "heart_rate": {"label": "心率", "unit": "次/分"},
    "systolic": {"label": "收缩压", "unit": "mmHg"},
    "diastolic": {"label": "舒张压", "unit": "mmHg"},
    "spo2": {"label": "血氧饱和度", "unit": "%"},
    "temperature": {"label": "体温", "unit": "℃"},
}

LEVEL_LABELS = {"warning": "预警", "critical": "严重"}

LOG_ACTIONS = (
    "REGISTER",
    "LOGIN",
    "LOGOUT",
    "UPDATE_PROFILE",
    "DELETE_USER",
    "CREATE_PATIENT",
    "UPDATE_PATIENT",
    "DELETE_PATIENT",
    "CREATE_RULE",
    "UPDATE_RULE",
    "DELETE_RULE",
    "UPDATE_TEMPLATE",
    "ACK_ALERT",
)

# 通知模板占位符（§7.7，顺序固定）
TEMPLATE_PLACEHOLDERS = (
    {"key": "patient_name", "desc": "患者姓名"},
    {"key": "bed_no", "desc": "床号"},
    {"key": "ward", "desc": "病区"},
    {"key": "metric_name", "desc": "指标中文名"},
    {"key": "value", "desc": "指标值"},
    {"key": "unit", "desc": "单位"},
    {"key": "level", "desc": "级别中文"},
    {"key": "threshold_desc", "desc": "阈值描述"},
    {"key": "time", "desc": "当前时间"},
)


# ---------------------------------------------------------------------------
# 时间与数值格式
# ---------------------------------------------------------------------------
def now_str() -> str:
    """本机本地时间，格式 YYYY-MM-DD HH:MM:SS（禁止 UTC / ISO T/Z）。"""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def today_str() -> str:
    """本机本地日期，格式 YYYY-MM-DD。"""
    return datetime.now().strftime("%Y-%m-%d")


def fmt_num(value: Any) -> str:
    """数值展示：最多保留有效小数并去掉多余的 0，如 60.0→60、36.8→36.8。"""
    if value is None:
        return ""
    return f"{float(value):g}"


def is_number(value: Any) -> bool:
    """是否为 JSON 数值（int/float 且不是 bool；数字字符串不算）。"""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def threshold_desc(metric: str, min_value, max_value) -> str:
    """阈值描述（§5.5 固定格式）。"""
    info = METRICS[metric]
    label, unit = info["label"], info["unit"]
    has_min = min_value is not None
    has_max = max_value is not None
    if has_min and has_max:
        return f"{label}不在 [{fmt_num(min_value)}, {fmt_num(max_value)}] {unit} 范围内"
    if has_min:
        return f"{label}低于 {fmt_num(min_value)}{unit}"
    if has_max:
        return f"{label}高于 {fmt_num(max_value)}{unit}"
    return f"{label}阈值未设置"


# ---------------------------------------------------------------------------
# 统一响应与异常
# ---------------------------------------------------------------------------
class ApiError(Exception):
    """业务异常：由 create_app 注册的处理器统一转成 api_error 响应。"""

    def __init__(self, code: int, message: str | None = None):
        self.code = code
        self.message = message or DEFAULT_ERROR_MESSAGES.get(code, "请求失败")
        super().__init__(self.message)


def ok(data=None, message: str = "ok"):
    """成功响应（HTTP 200）。"""
    return jsonify({"code": 0, "message": message, "data": data})


def api_error(code: int, message: str | None = None, http_status: int | None = None):
    """失败响应：HTTP 状态由 ERROR_HTTP 映射（可显式覆盖，如 405）。"""
    if message is None:
        message = DEFAULT_ERROR_MESSAGES.get(code, "请求失败")
    status = http_status or ERROR_HTTP.get(code, 500)
    resp = jsonify({"code": code, "message": message, "data": None})
    resp.status_code = status
    return resp


# ---------------------------------------------------------------------------
# 请求解析辅助
# ---------------------------------------------------------------------------
def get_json_obj() -> dict:
    """解析 JSON 请求体为 dict：空请求体返回 {}；解析失败抛 1010；非对象抛 1001。"""
    raw = request.get_data(cache=True)
    if not raw:
        return {}
    data = request.get_json(silent=True)
    if data is None:
        raise ApiError(1010, "JSON 请求体解析失败")
    if not isinstance(data, dict):
        raise ApiError(1001, "请求体必须为 JSON 对象")
    return data


def parse_ascii_int(raw: str) -> int | None:
    """把查询参数文本转成十进制整数；只接受 ASCII 数字（可带一个负号），非法返回 None。

    不能用 str.isdigit() 判定：'²'、'١٢' 这类字符 isdigit() 为 True，但 int() 会抛 ValueError。
    """
    body = raw[1:] if raw.startswith("-") else raw
    if not body or not (body.isascii() and body.isdigit()):
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def parse_pagination(default_size: int = 20, max_size: int = 100) -> tuple[int, int]:
    """解析 page / page_size 查询参数；非法或越界统一抛 1001 分页参数不合法。"""
    raw_page = request.args.get("page", "").strip()
    raw_size = request.args.get("page_size", "").strip()
    page = 1
    if raw_page != "":
        parsed = parse_ascii_int(raw_page)
        if parsed is None or parsed < 1:
            raise ApiError(1001, "分页参数不合法")
        page = parsed
    page_size = default_size
    if raw_size != "":
        parsed = parse_ascii_int(raw_size)
        if parsed is None or parsed < 1 or parsed > max_size:
            raise ApiError(1001, "分页参数不合法")
        page_size = parsed
    return page, page_size


# ---------------------------------------------------------------------------
# 字段校验辅助（G2 起各接口共用）
# ---------------------------------------------------------------------------
def has_control_chars(text: str) -> bool:
    """是否包含 ASCII 控制字符（含换行、制表符等）。"""
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in text)


def require_field(data: dict, key: str):
    """请求体缺少必填字段 → 1001 缺少参数 <key>。"""
    if key not in data:
        raise ApiError(1001, f"缺少参数 {key}")
    return data[key]


def parse_text(value, name: str, *, min_len: int = 0, max_len: int | None = None,
               allow_control: bool = False) -> str:
    """校验文本字段：必须是字符串，strip 后检查长度与控制字符；失败抛 1001。"""
    if not isinstance(value, str):
        raise ApiError(1001, f"参数 {name} 不合法")
    value = value.strip()
    if len(value) < min_len or (max_len is not None and len(value) > max_len):
        raise ApiError(1001, f"参数 {name} 不合法")
    if not allow_control and has_control_chars(value):
        raise ApiError(1001, f"参数 {name} 不合法")
    return value


def parse_number(value, name: str) -> float:
    """校验数值字段：必须是 JSON 数字（bool 不算）且有限；失败抛 1001。"""
    import math

    if not is_number(value) or not math.isfinite(float(value)):
        raise ApiError(1001, f"参数 {name} 不合法")
    return float(value)


def parse_bool(value, name: str) -> bool:
    """校验布尔字段：必须是 JSON 布尔值（0/1 不算）；失败抛 1001。"""
    if not isinstance(value, bool):
        raise ApiError(1001, f"参数 {name} 不合法")
    return value


def like_pattern(keyword: str) -> str:
    """把关键字转成参数化 LIKE 模式（转义 \\、%、_，SQL 需配合 ESCAPE '\\'）。"""
    escaped = keyword.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def parse_int_arg(name: str, default=None, required: bool = False):
    """解析整数查询参数；未传时按 required 返回默认值或抛 1001。"""
    raw = request.args.get(name)
    if raw is None or raw.strip() == "":
        if required:
            raise ApiError(1001, f"缺少参数 {name}")
        return default
    raw = raw.strip()
    value = parse_ascii_int(raw)
    if value is None:
        raise ApiError(1001, f"参数 {name} 必须为整数")
    return value


def request_ip() -> str:
    """取客户端 IP：优先 X-Forwarded-For 第一段，否则 remote_addr。"""
    xff = request.headers.get("X-Forwarded-For", "")
    if xff:
        return xff.split(",")[0].strip()[:64]
    return (request.remote_addr or "")[:64]


# ---------------------------------------------------------------------------
# 当前用户与认证装饰器
# ---------------------------------------------------------------------------
def get_current_user() -> dict | None:
    """按 session["uid"] 查库返回当前用户 dict（不含 password_hash）；未登录/已删返回 None。"""
    if "current_user" in g:
        return g.current_user
    user = None
    uid = session.get("uid")
    if uid is not None:
        try:
            uid_int = int(uid)
        except (TypeError, ValueError):
            uid_int = None
        if uid_int is not None:
            row = get_db().execute(
                "SELECT id, username, real_name, role, phone, created_at FROM users WHERE id = ?",
                (uid_int,),
            ).fetchone()
            if row is not None:
                user = dict(row)
            else:
                # 用户已被删除：会话即时失效
                session.clear()
                g.pop("current_user", None)
    g.current_user = user
    return user


def login_required(fn):
    """未登录 → 1002；已登录则视图内可直接用 get_current_user()。"""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        if get_current_user() is None:
            return api_error(1002, "未登录或会话已失效")
        return fn(*args, **kwargs)

    return wrapper


def admin_required(fn):
    """未登录 → 1002；非管理员 → 1003。"""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = get_current_user()
        if user is None:
            return api_error(1002, "未登录或会话已失效")
        if user.get("role") != "admin":
            return api_error(1003, "无权限执行该操作")
        return fn(*args, **kwargs)

    return wrapper


def device_required(fn):
    """校验请求头 X-Device-Token；缺失或错误 → 1003 设备令牌无效。"""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        token = request.headers.get("X-Device-Token", "")
        expected = config.DEVICE_TOKEN
        if not token or not hmac.compare_digest(token.encode("utf-8"), expected.encode("utf-8")):
            return api_error(1003, "设备令牌无效")
        return fn(*args, **kwargs)

    return wrapper


# ---------------------------------------------------------------------------
# 操作日志
# ---------------------------------------------------------------------------
def write_log(action: str, target_type: str = "", target_id="", detail: str = "", user=None) -> None:
    """写入 operation_logs 并 commit。

    - action 必须属于 LOG_ACTIONS；
    - user 不传时取当前登录用户；注册等无登录态场景显式传新用户 dict（含 id、username）；
    - username 保存当时用户名快照；detail 截断到 255 字符。
    """
    if action not in LOG_ACTIONS:
        raise ValueError(f"未定义的日志动作: {action}")
    if user is None:
        user = get_current_user()
    elif not isinstance(user, dict):
        user = dict(user)
    user = user or {}
    user_id = user.get("id")
    username = user.get("username") or ""
    db = get_db()
    db.execute(
        "INSERT INTO operation_logs (user_id, username, action, target_type, target_id, detail, ip, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            user_id,
            str(username),
            action,
            str(target_type or ""),
            "" if target_id is None else str(target_id),
            str(detail or "")[:255],
            request_ip(),
            now_str(),
        ),
    )
    db.commit()
