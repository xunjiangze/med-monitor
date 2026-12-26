"""患者管理（§7.4）。"""
from flask import Blueprint, request

from .common import (
    ApiError, get_json_obj, like_pattern, login_required, now_str, ok,
    parse_pagination, parse_text, require_field, write_log,
)
from .db import get_db

patients_bp = Blueprint("patients", __name__, url_prefix="/api/patients")


def _patient_fields():
    data = get_json_obj()
    age = require_field(data, "age")
    if type(age) is not int or not 0 <= age <= 120:
        raise ApiError(1001, "参数 age 必须为 0–120 的整数")
    gender = parse_text(require_field(data, "gender"), "gender")
    if gender not in ("M", "F"):
        raise ApiError(1001, "参数 gender 必须为 M 或 F")

    fields = {"age": age, "gender": gender}
    for key, size in (("name", 20), ("bed_no", 10), ("ward", 20)):
        fields[key] = parse_text(require_field(data, key), key, min_len=1, max_len=size)
    for key, size in (("contact", 30), ("medical_note", 200)):
        fields[key] = parse_text(data.get(key, ""), key, max_len=size)
    return fields


def find_patient(patient_id):
    """体征上报和查询同样需要检查患者是否存在。"""
    if not 1 <= patient_id <= 2**63 - 1:
        raise ApiError(1004)
    row = get_db().execute("SELECT * FROM patients WHERE id = ?", (patient_id,)).fetchone()
    if row is None:
        raise ApiError(1004)
    return dict(row)


@patients_bp.get("")
@login_required
def list_patients():
    try:
        page, size = parse_pagination()
    except ValueError:
        raise ApiError(1001, "分页参数不合法") from None
    keyword = request.args.get("keyword", "").strip()
    where, params = "", []
    if keyword:
        where = (" WHERE name LIKE ? ESCAPE '\\' OR bed_no LIKE ? ESCAPE '\\'"
                 " OR ward LIKE ? ESCAPE '\\'")
        params = [like_pattern(keyword)] * 3

    db = get_db()
    total = db.execute("SELECT COUNT(*) FROM patients" + where, params).fetchone()[0]
    rows = db.execute(
        "SELECT * FROM patients" + where + " ORDER BY id DESC LIMIT ? OFFSET ?",
        params + [size, min(total, (page - 1) * size)],
    )
    return ok({"total": total, "items": [dict(row) for row in rows]})


@patients_bp.get("/<int:patient_id>")
@login_required
def patient_detail(patient_id):
    return ok(find_patient(patient_id))


@patients_bp.post("")
@login_required
def create_patient():
    fields = _patient_fields()
    with get_db() as db:
        patient_id = db.execute(
            "INSERT INTO patients (name, gender, age, bed_no, ward, contact, medical_note, "
            "created_at, updated_at) VALUES (:name, :gender, :age, :bed_no, :ward, "
            ":contact, :medical_note, :now, :now)",
            {**fields, "now": now_str()},
        ).lastrowid
        patient = find_patient(patient_id)
        # 公共 write_log 会提交当前连接，因此在所有业务写入完成后调用。
        write_log("CREATE_PATIENT", "patient", patient_id, f"新增患者 {patient['name']}")
    return ok(patient)


@patients_bp.put("/<int:patient_id>")
@login_required
def update_patient(patient_id):
    fields = _patient_fields()
    with get_db() as db:
        if patient_id > 2**63 - 1:
            raise ApiError(1004)
        updated = db.execute(
            "UPDATE patients SET name=:name, gender=:gender, age=:age, bed_no=:bed_no, "
            "ward=:ward, contact=:contact, medical_note=:medical_note, updated_at=:now "
            "WHERE id=:id",
            {**fields, "now": now_str(), "id": patient_id},
        )
        if not updated.rowcount:
            raise ApiError(1004)
        patient = find_patient(patient_id)
        write_log("UPDATE_PATIENT", "patient", patient_id,
                  f"修改患者 {patient['name']}(id={patient_id})")
    return ok(patient)


@patients_bp.delete("/<int:patient_id>")
@login_required
def delete_patient(patient_id):
    with get_db() as db:
        db.execute("BEGIN IMMEDIATE")
        patient = find_patient(patient_id)
        db.execute("DELETE FROM patients WHERE id = ?", (patient_id,))
        write_log("DELETE_PATIENT", "patient", patient_id,
                  f"删除患者 {patient['name']}(id={patient_id})")
    return ok()
