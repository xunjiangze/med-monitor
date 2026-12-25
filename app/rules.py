"""告警规则接口（Owner: A）。

路由前缀：/api/rules
- GET    /api/rules       规则列表（登录，按 id ASC，不分页）
- POST   /api/rules       新增规则（管理员）
- PUT    /api/rules/{id}  修改规则（管理员，全部字段必填）
- DELETE /api/rules/{id}  删除规则（管理员；历史告警 rule_id 置 NULL）

RuleOut：enabled 为 JSON 布尔；min_value/max_value 为数字或 null。
"""
from flask import Blueprint

from .common import (
    LEVEL_LABELS,
    METRICS,
    ApiError,
    admin_required,
    get_json_obj,
    login_required,
    now_str,
    ok,
    parse_bool,
    parse_number,
    parse_text,
    require_field,
    write_log,
)
from .db import get_db

rules_bp = Blueprint("rules", __name__, url_prefix="/api/rules")

_RULE_COLS = "id, name, metric, min_value, max_value, level, enabled, updated_at"


def rule_out(row) -> dict:
    """RuleOut 结构。"""
    return {
        "id": row["id"],
        "name": row["name"],
        "metric": row["metric"],
        "min_value": row["min_value"],
        "max_value": row["max_value"],
        "level": row["level"],
        "enabled": bool(row["enabled"]),
        "updated_at": row["updated_at"],
    }


def _parse_bounds(data: dict, *, require_keys: bool) -> tuple[float | None, float | None]:
    """解析并校验 min_value / max_value。"""
    if require_keys:
        raw_min = require_field(data, "min_value")
        raw_max = require_field(data, "max_value")
    else:
        raw_min = data.get("min_value")
        raw_max = data.get("max_value")

    min_value = None if raw_min is None else parse_number(raw_min, "min_value")
    max_value = None if raw_max is None else parse_number(raw_max, "max_value")

    if min_value is None and max_value is None:
        raise ApiError(1001, "下限与上限至少填写一个")
    if min_value is not None and max_value is not None and min_value >= max_value:
        raise ApiError(1001, "下限必须小于上限")
    return min_value, max_value


def _parse_payload(data: dict, *, require_all: bool) -> dict:
    """校验规则请求体；require_all=True 用于 PUT（全部字段必填，含 enabled）。"""
    name = parse_text(require_field(data, "name"), "name", min_len=1, max_len=30)

    metric = require_field(data, "metric")
    if not isinstance(metric, str) or metric not in METRICS:
        raise ApiError(1001, "参数 metric 不合法")

    min_value, max_value = _parse_bounds(data, require_keys=require_all)

    level = require_field(data, "level")
    if not isinstance(level, str) or level not in LEVEL_LABELS:
        raise ApiError(1001, "参数 level 不合法")

    if require_all:
        enabled = parse_bool(require_field(data, "enabled"), "enabled")
    else:
        enabled = True
        if "enabled" in data:
            enabled = parse_bool(data["enabled"], "enabled")

    return {
        "name": name,
        "metric": metric,
        "min_value": min_value,
        "max_value": max_value,
        "level": level,
        "enabled": 1 if enabled else 0,
    }


@rules_bp.get("")
@login_required
def list_rules():
    rows = get_db().execute(f"SELECT {_RULE_COLS} FROM rules ORDER BY id ASC").fetchall()
    return ok([rule_out(r) for r in rows])


@rules_bp.post("")
@admin_required
def create_rule():
    payload = _parse_payload(get_json_obj(), require_all=False)
    db = get_db()
    dup = db.execute("SELECT id FROM rules WHERE name = ?", (payload["name"],)).fetchone()
    if dup is not None:
        raise ApiError(1005, "规则名称已存在")

    cur = db.execute(
        "INSERT INTO rules (name, metric, min_value, max_value, level, enabled, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            payload["name"],
            payload["metric"],
            payload["min_value"],
            payload["max_value"],
            payload["level"],
            payload["enabled"],
            now_str(),
        ),
    )
    db.commit()
    rule_id = cur.lastrowid
    write_log("CREATE_RULE", "rule", rule_id, f"新增规则 {payload['name']}")
    row = db.execute(f"SELECT {_RULE_COLS} FROM rules WHERE id = ?", (rule_id,)).fetchone()
    return ok(rule_out(row))


@rules_bp.put("/<int:rule_id>")
@admin_required
def update_rule(rule_id: int):
    db = get_db()
    existing = db.execute("SELECT id FROM rules WHERE id = ?", (rule_id,)).fetchone()
    if existing is None:
        raise ApiError(1004, "资源不存在")

    payload = _parse_payload(get_json_obj(), require_all=True)
    dup = db.execute(
        "SELECT id FROM rules WHERE name = ? AND id != ?", (payload["name"], rule_id)
    ).fetchone()
    if dup is not None:
        raise ApiError(1005, "规则名称已存在")

    db.execute(
        "UPDATE rules SET name = ?, metric = ?, min_value = ?, max_value = ?, level = ?, enabled = ?, updated_at = ? "
        "WHERE id = ?",
        (
            payload["name"],
            payload["metric"],
            payload["min_value"],
            payload["max_value"],
            payload["level"],
            payload["enabled"],
            now_str(),
            rule_id,
        ),
    )
    db.commit()
    write_log("UPDATE_RULE", "rule", rule_id, f"修改规则 {payload['name']}(id={rule_id})")
    row = db.execute(f"SELECT {_RULE_COLS} FROM rules WHERE id = ?", (rule_id,)).fetchone()
    return ok(rule_out(row))


@rules_bp.delete("/<int:rule_id>")
@admin_required
def delete_rule(rule_id: int):
    db = get_db()
    existing = db.execute("SELECT id, name FROM rules WHERE id = ?", (rule_id,)).fetchone()
    if existing is None:
        raise ApiError(1004, "资源不存在")

    db.execute("DELETE FROM rules WHERE id = ?", (rule_id,))
    db.commit()
    write_log("DELETE_RULE", "rule", rule_id, f"删除规则 {existing['name']}(id={rule_id})")
    return ok(None)
