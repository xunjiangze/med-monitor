"""体征上报、历史数据、趋势与看板（§7.5）。"""
import re
from datetime import datetime

from flask import Blueprint, request

from . import notify
from .common import (
    METRICS, ApiError, device_required, get_json_obj, is_number, login_required,
    now_str, ok, parse_int_arg, parse_text, require_field, threshold_desc, today_str,
)
from .db import get_db
from .patients import find_patient

vitals_bp = Blueprint("vitals", __name__, url_prefix="/api")
_RANGES = {
    "heart_rate": (20, 250), "systolic": (40, 300), "diastolic": (20, 200),
    "spo2": (50, 100), "temperature": (30, 45),
}
_PLACEHOLDER = re.compile(r"\$\{([a-zA-Z_][a-zA-Z0-9_]*)\}")


def _read_report():
    data = get_json_obj()
    patient_id = require_field(data, "patient_id")
    if type(patient_id) is not int:
        raise ApiError(1001, "参数 patient_id 必须为整数")
    sample = {"patient_id": patient_id}
    for key, (low, high) in _RANGES.items():
        value = require_field(data, key)
        if not is_number(value) or not low <= value <= high:
            raise ApiError(1001, f"参数 {key} 必须在 {low}–{high} 之间")
        sample[key] = value
    stamp = parse_text(data.get("measured_at", now_str()), "measured_at")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", stamp):
        raise ApiError(1001, "参数 measured_at 格式不合法")
    try:
        datetime.strptime(stamp, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        raise ApiError(1001, "参数 measured_at 时间不合法") from None
    sample["measured_at"] = stamp
    return sample


def _enabled_rules(db):
    return db.execute("SELECT * FROM rules WHERE enabled=1 ORDER BY id").fetchall()


def _matches(sample, rules):
    """上报与看板使用相同的严格边界。按规则返回，允许同一指标多次命中。"""
    for rule in rules:
        value = sample[rule["metric"]]
        low, high = rule["min_value"], rule["max_value"]
        if (low is not None and value < low) or (high is not None and value > high):
            yield rule


def _message(body, ctx):
    # G2 的公共渲染器会二次解释模板。含额外左花括号的文本或字段只做
    # 单次业务占位符替换，确保患者输入始终是普通文本。
    if "{" in _PLACEHOLDER.sub("", body) or any("{" in v for v in ctx.values()):
        return _PLACEHOLDER.sub(lambda m: ctx.get(m[1], m[0]), body)
    return notify.render_notification(body, ctx)


def _create_alerts(db, patient, sample, vital_id):
    hits = list(_matches(sample, _enabled_rules(db)))
    if not hits:
        return []
    _, body = notify.get_saved_template()
    created_at = now_str()
    ids = []
    for rule in hits:
        metric, level = rule["metric"], rule["level"]
        value = sample[metric]
        desc = threshold_desc(metric, rule["min_value"], rule["max_value"])
        ctx = notify.build_context(patient, metric, value, level, desc, created_at)
        cursor = db.execute(
            "INSERT INTO alerts (patient_id, vital_id, rule_id, metric, value, threshold_desc, "
            "level, message, status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)",
            (patient["id"], vital_id, rule["id"], metric, value, desc, level,
             _message(body, ctx), created_at),
        )
        ids.append(cursor.lastrowid)
    return ids


@vitals_bp.post("/vitals/report")
@device_required
def report():
    sample = _read_report()
    with get_db() as db:
        # 从校验患者到写完所有告警使用同一事务，任何一步失败均回滚。
        db.execute("BEGIN IMMEDIATE")
        patient = find_patient(sample["patient_id"])
        vital_id = db.execute(
            "INSERT INTO vitals (patient_id, heart_rate, systolic, diastolic, spo2, "
            "temperature, measured_at) VALUES (:patient_id, :heart_rate, :systolic, "
            ":diastolic, :spo2, :temperature, :measured_at)", sample,
        ).lastrowid
        ids = _create_alerts(db, patient, sample, vital_id)
    return ok({"vital_id": vital_id, "alerts_created": ids})


def _query_args(default, maximum, *, required=False):
    try:
        patient_id = parse_int_arg("patient_id", required=required)
        limit = parse_int_arg("limit", default=default)
    except ValueError:
        raise ApiError(1001, "患者编号或条数不合法") from None
    if not 1 <= limit <= maximum:
        raise ApiError(1001, f"参数 limit 必须在 1–{maximum} 之间")
    return patient_id, limit


@vitals_bp.get("/vitals")
@login_required
def list_vitals():
    patient_id, limit = _query_args(50, 200)
    sql, params = "SELECT * FROM vitals", []
    if patient_id is not None:
        find_patient(patient_id)
        sql += " WHERE patient_id=?"
        params.append(patient_id)
    rows = get_db().execute(sql + " ORDER BY id DESC LIMIT ?", params + [limit])
    return ok([dict(row) for row in rows])


@vitals_bp.get("/vitals/trend")
@login_required
def trend():
    patient_id, limit = _query_args(20, 100, required=True)
    metric = request.args.get("metric", "").strip()
    if metric not in METRICS:
        raise ApiError(1001, "参数 metric 不合法")
    find_patient(patient_id)
    # 列名仅来自 METRICS 白名单，按插入顺序取最新 N 条再反转。
    rows = get_db().execute(
        f"SELECT measured_at, {metric} AS value FROM vitals "
        "WHERE patient_id=? ORDER BY id DESC LIMIT ?", (patient_id, limit),
    ).fetchall()
    return ok([dict(row) for row in reversed(rows)])


def _card(row, rules):
    card = {key: row[key] for key in ("id", "name", "gender", "age", "bed_no", "ward")}
    latest = None
    hits = []
    if row["measured_at"] is not None:
        latest = {key: row[key] for key in (*METRICS, "measured_at")}
        hits = list(_matches(latest, rules))
    metrics = {hit["metric"] for hit in hits}
    levels = {hit["level"] for hit in hits}
    card["latest"] = latest
    card["abnormal_metrics"] = [key for key in METRICS if key in metrics]
    card["alert_level"] = next((k for k in ("critical", "warning") if k in levels), None)
    return card


@vitals_bp.get("/dashboard")
@login_required
def dashboard():
    with get_db() as db:
        # 轮询时保持统计和最新读数在同一个快照内。
        db.execute("BEGIN")
        rules = _enabled_rules(db)
        rows = db.execute(
            "SELECT p.id, p.name, p.gender, p.age, p.bed_no, p.ward, v.measured_at, "
            "v.heart_rate, v.systolic, v.diastolic, v.spo2, v.temperature "
            "FROM patients p LEFT JOIN vitals v ON v.id=("
            "SELECT id FROM vitals WHERE patient_id=p.id ORDER BY id DESC LIMIT 1"
            ") ORDER BY p.id"
        )
        cards = [_card(row, rules) for row in rows]
        counts = db.execute(
            "SELECT COUNT(CASE WHEN status='pending' THEN 1 END) AS pending_alert_count, "
            "COUNT(CASE WHEN created_at LIKE ? THEN 1 END) AS today_alert_count FROM alerts",
            (today_str() + "%",),
        ).fetchone()
    summary = dict(counts, patient_count=len(cards), rule_count=len(rules))
    return ok({"summary": summary, "patients": cards})
