"""告警查询与处置（§7.8）。"""
from flask import Blueprint, request

from .common import (
    ApiError, get_current_user, get_json_obj, login_required, now_str,
    ok, parse_int_arg, parse_pagination, parse_text, write_log,
)
from .db import get_db

alerts_bp = Blueprint("alerts", __name__, url_prefix="/api/alerts")

_ALERT_QUERY = """
    SELECT a.id, a.patient_id, p.name AS patient_name, p.bed_no,
           a.metric, a.value, a.threshold_desc, a.level, a.message, a.status,
           a.created_at, a.handled_by_name, a.handled_at, a.handle_note
    FROM alerts a JOIN patients p ON p.id = a.patient_id
"""


@alerts_bp.get("")
@login_required
def list_alerts():
    try:
        page, size = parse_pagination()
        patient_id = parse_int_arg("patient_id")
    except ValueError:
        raise ApiError(1001, "患者编号或分页参数不合法") from None
    status = request.args.get("status", "pending").strip()
    if status not in ("pending", "acked", "all"):
        raise ApiError(1001, "参数 status 不合法")
    filters, params = [], []
    if status != "all":
        filters.append("a.status = ?")
        params.append(status)
    if patient_id is not None:
        if not 1 <= patient_id <= 2**63 - 1:
            return ok({"total": 0, "items": []})
        filters.append("a.patient_id = ?")
        params.append(patient_id)
    where = " WHERE " + " AND ".join(filters) if filters else ""

    db = get_db()
    total = db.execute("SELECT COUNT(*) FROM alerts a" + where, params).fetchone()[0]
    rows = db.execute(
        _ALERT_QUERY + where + " ORDER BY a.id DESC LIMIT ? OFFSET ?",
        params + [size, min(total, (page - 1) * size)],
    )
    return ok({"total": total, "items": [dict(row) for row in rows]})


@alerts_bp.post("/<int:alert_id>/ack")
@login_required
def acknowledge(alert_id):
    note = parse_text(get_json_obj().get("handle_note", ""), "handle_note", max_len=200)
    user = get_current_user()
    if alert_id > 2**63 - 1:
        raise ApiError(1004)
    with get_db() as db:
        # 在同一条更新中判定状态，避免两个请求互相覆盖处理记录。
        updated = db.execute(
            "UPDATE alerts SET status='acked', handled_by=?, handled_by_name=?, "
            "handled_at=?, handle_note=? WHERE id=? AND status='pending'",
            (user["id"], user["real_name"] or user["username"], now_str(), note, alert_id),
        )
        row = db.execute(_ALERT_QUERY + " WHERE a.id=?", (alert_id,)).fetchone()
        if row is None:
            raise ApiError(1004)
        if not updated.rowcount:
            raise ApiError(1005, "该告警已处理")
        write_log("ACK_ALERT", "alert", alert_id, f"处理告警(id={alert_id})：{note}")
    return ok(dict(row))
