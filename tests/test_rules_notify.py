"""告警规则与通知模板接口测试（Owner: A）。

覆盖：
- 规则列表（登录）、新增/修改/删除（管理员）的权限、校验、重名 1005、不存在 1004、
  默认 enabled、PUT 全字段必填、操作日志；
- 通知模板查看（登录）、保存（管理员，类型/长度校验、写日志）、
  预览（管理员，默认取已保存值、草稿不落库、字段校验、不写日志）；
- render_alert_message 供 B 的体征上报生成告警 message 使用。

注意：本文件只断言 v1.0-vuln 与 v1.1-fixed 都应成立的行为（合法占位符渲染、参数校验），
不包含漏洞利用断言（如 {{7*7}} 变成 49）；SSTI 复现与修复验证用例由 E 在
tests/test_security_notify.py 编写（见《任务说明手册》§10.5 / §12.1）。
"""
import pytest

from app.common import now_str
from app.db import get_db
from app.notify import render_alert_message

RULE_KEYS = {"id", "name", "metric", "min_value", "max_value", "level", "enabled", "updated_at"}
PLACEHOLDER_KEYS = ["patient_name", "bed_no", "ward", "metric_name", "value", "unit", "level", "threshold_desc", "time"]

VALID_RULE = {
    "name": "体温过低",
    "metric": "temperature",
    "min_value": 35.0,
    "max_value": None,
    "level": "warning",
    "enabled": True,
}


def _db_all(app, sql, params=()):
    with app.app_context():
        return [dict(r) for r in get_db().execute(sql, params).fetchall()]


def _logs(app, action):
    return _db_all(app, "SELECT * FROM operation_logs WHERE action = ? ORDER BY id", (action,))


# ---------------------------------------------------------------------------
# 告警规则
# ---------------------------------------------------------------------------
def test_rules_list_requires_login(client):
    resp = client.get("/api/rules")
    assert resp.status_code == 401
    assert resp.get_json()["code"] == 1002


def test_rules_list_for_staff(staff_client):
    resp = staff_client.get("/api/rules")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["code"] == 0
    items = body["data"]
    assert len(items) == 5
    assert [r["id"] for r in items] == sorted(r["id"] for r in items)
    for item in items:
        assert set(item.keys()) == RULE_KEYS
        assert isinstance(item["enabled"], bool)
        assert item["level"] in ("warning", "critical")
    first = items[0]
    assert first["name"] == "心率过低"
    assert first["metric"] == "heart_rate"
    assert first["min_value"] == 60.0
    assert first["max_value"] is None
    assert first["enabled"] is True


def test_rules_create_requires_admin(staff_client):
    resp = staff_client.post("/api/rules", json=VALID_RULE)
    assert resp.status_code == 403
    assert resp.get_json()["code"] == 1003


def test_rules_create_success_default_enabled_and_log(admin_client, app):
    payload = dict(VALID_RULE)
    payload.pop("enabled")
    resp = admin_client.post("/api/rules", json=payload)
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["code"] == 0
    data = body["data"]
    assert set(data.keys()) == RULE_KEYS
    assert data["name"] == "体温过低"
    assert data["metric"] == "temperature"
    assert data["min_value"] == 35.0
    assert data["max_value"] is None
    assert data["level"] == "warning"
    assert data["enabled"] is True  # 缺省 true
    assert data["updated_at"]

    logs = _logs(app, "CREATE_RULE")
    assert len(logs) == 1
    assert logs[0]["target_type"] == "rule"
    assert logs[0]["target_id"] == str(data["id"])
    assert logs[0]["detail"] == "新增规则 体温过低"


def test_rules_create_with_both_bounds(admin_client):
    payload = {
        "name": "体温范围",
        "metric": "temperature",
        "min_value": 36.0,
        "max_value": 37.3,
        "level": "critical",
        "enabled": False,
    }
    resp = admin_client.post("/api/rules", json=payload)
    assert resp.status_code == 200
    data = resp.get_json()["data"]
    assert data["min_value"] == 36.0 and data["max_value"] == 37.3
    assert data["level"] == "critical"
    assert data["enabled"] is False


def test_rules_create_duplicate_name(admin_client):
    resp = admin_client.post("/api/rules", json={"name": "心率过高", "metric": "heart_rate", "max_value": 120, "level": "warning"})
    assert resp.status_code == 409
    body = resp.get_json()
    assert body["code"] == 1005 and body["message"] == "规则名称已存在"


@pytest.mark.parametrize(
    "payload",
    [
        {k: v for k, v in VALID_RULE.items() if k != "name"},            # 缺 name
        {**VALID_RULE, "name": ""},                                      # 空名
        {**VALID_RULE, "name": "规" * 31},                               # 名称过长
        {**VALID_RULE, "name": 123},                                     # 类型错
        {**VALID_RULE, "name": "换\n行"},                                # 控制字符
        {**VALID_RULE, "metric": "blood_sugar"},                         # 非法指标
        {**VALID_RULE, "metric": None},
        {**VALID_RULE, "min_value": "35"},                               # 数字字符串不算数字
        {**VALID_RULE, "max_value": True},                               # 布尔不算数字
        {**VALID_RULE, "min_value": None, "max_value": None},            # 上下限都空
        {k: v for k, v in VALID_RULE.items() if k != "min_value"},       # 上限有、下限键缺失
        {**VALID_RULE, "min_value": 40, "max_value": 35},                # min > max
        {**VALID_RULE, "min_value": 36, "max_value": 36},                # min == max
        {**VALID_RULE, "level": "info"},                                 # 非法级别
        {k: v for k, v in VALID_RULE.items() if k != "level"},           # 缺 level
        {**VALID_RULE, "enabled": 1},                                    # 非 JSON 布尔
        {**VALID_RULE, "enabled": "true"},
    ],
)
def test_rules_create_invalid_payload(admin_client, payload):
    resp = admin_client.post("/api/rules", json=payload)
    assert resp.status_code == 400, payload
    body = resp.get_json()
    assert body["code"] == 1001, payload
    assert body["data"] is None


def test_rules_update_requires_admin(staff_client):
    resp = staff_client.put("/api/rules/1", json=VALID_RULE)
    assert resp.status_code == 403
    assert resp.get_json()["code"] == 1003


def test_rules_update_success_and_log(admin_client, app):
    rules = admin_client.get("/api/rules").get_json()["data"]
    target = rules[0]  # 心率过低
    payload = {
        "name": "心率过低-改",
        "metric": "heart_rate",
        "min_value": 55.5,
        "max_value": None,
        "level": "critical",
        "enabled": False,
    }
    resp = admin_client.put(f"/api/rules/{target['id']}", json=payload)
    assert resp.status_code == 200
    data = resp.get_json()["data"]
    assert data["id"] == target["id"]
    assert data["name"] == "心率过低-改"
    assert data["min_value"] == 55.5
    assert data["max_value"] is None
    assert data["level"] == "critical"
    assert data["enabled"] is False

    refreshed = admin_client.get("/api/rules").get_json()["data"]
    assert refreshed[0]["name"] == "心率过低-改"
    assert refreshed[0]["enabled"] is False

    logs = _logs(app, "UPDATE_RULE")
    assert len(logs) == 1
    assert logs[0]["target_id"] == str(target["id"])
    assert logs[0]["detail"] == f"修改规则 心率过低-改(id={target['id']})"


def test_rules_update_all_fields_required(admin_client):
    base = {
        "name": "心率过低",
        "metric": "heart_rate",
        "min_value": 60,
        "max_value": None,
        "level": "warning",
        "enabled": True,
    }
    for missing in ("name", "metric", "min_value", "max_value", "level", "enabled"):
        payload = {k: v for k, v in base.items() if k != missing}
        resp = admin_client.put("/api/rules/1", json=payload)
        assert resp.status_code == 400, missing
        assert resp.get_json()["code"] == 1001, missing


def test_rules_update_duplicate_name_and_not_found(admin_client):
    rules = admin_client.get("/api/rules").get_json()["data"]
    other_name = rules[1]["name"]
    payload = {
        "name": other_name,
        "metric": rules[0]["metric"],
        "min_value": rules[0]["min_value"],
        "max_value": rules[0]["max_value"],
        "level": rules[0]["level"],
        "enabled": True,
    }
    resp = admin_client.put(f"/api/rules/{rules[0]['id']}", json=payload)
    assert resp.status_code == 409
    assert resp.get_json()["code"] == 1005

    # 保持自己原名可以保存
    ok_payload = {**payload, "name": rules[0]["name"]}
    assert admin_client.put(f"/api/rules/{rules[0]['id']}", json=ok_payload).get_json()["code"] == 0

    resp = admin_client.put("/api/rules/9999", json=ok_payload)
    assert resp.status_code == 404
    assert resp.get_json()["code"] == 1004

    # 非整数路径 id → 404 JSON 1004
    resp = admin_client.put("/api/rules/abc", json=ok_payload)
    assert resp.status_code == 404
    assert resp.get_json()["code"] == 1004


def test_rules_delete_requires_admin(staff_client):
    resp = staff_client.delete("/api/rules/1")
    assert resp.status_code == 403
    assert resp.get_json()["code"] == 1003


def test_rules_delete_success_and_log(admin_client, app):
    rules = admin_client.get("/api/rules").get_json()["data"]
    target = rules[-1]
    resp = admin_client.delete(f"/api/rules/{target['id']}")
    assert resp.status_code == 200
    assert resp.get_json() == {"code": 0, "message": "ok", "data": None}

    after = admin_client.get("/api/rules").get_json()["data"]
    assert len(after) == 4
    assert target["id"] not in {r["id"] for r in after}

    logs = _logs(app, "DELETE_RULE")
    assert len(logs) == 1
    assert logs[0]["target_type"] == "rule"
    assert logs[0]["target_id"] == str(target["id"])
    assert logs[0]["detail"] == f"删除规则 {target['name']}(id={target['id']})"

    # 重复删除 → 1004
    resp = admin_client.delete(f"/api/rules/{target['id']}")
    assert resp.status_code == 404 and resp.get_json()["code"] == 1004


# ---------------------------------------------------------------------------
# 通知模板
# ---------------------------------------------------------------------------
def test_template_get_requires_login(client):
    resp = client.get("/api/notify/template")
    assert resp.status_code == 401
    assert resp.get_json()["code"] == 1002


def test_template_get_default_for_staff(staff_client):
    resp = staff_client.get("/api/notify/template")
    assert resp.status_code == 200
    data = resp.get_json()["data"]
    assert set(data.keys()) == {"title_template", "body_template", "placeholders"}
    assert data["title_template"] == "【${level}】${patient_name} 监测告警"
    assert "${patient_name}" in data["body_template"]
    assert [p["key"] for p in data["placeholders"]] == PLACEHOLDER_KEYS
    assert all(set(p.keys()) == {"key", "desc"} for p in data["placeholders"])


def test_template_save_requires_admin(staff_client):
    resp = staff_client.put("/api/notify/template", json={"title_template": "t", "body_template": "b"})
    assert resp.status_code == 403
    assert resp.get_json()["code"] == 1003


@pytest.mark.parametrize(
    "payload",
    [
        {"title_template": "标题"},
        {"body_template": "正文"},
        {"title_template": "", "body_template": "正文"},
        {"title_template": "标题", "body_template": "   "},
        {"title_template": "x" * 501, "body_template": "正文"},
        {"title_template": "标题", "body_template": "x" * 501},
        {"title_template": 123, "body_template": "正文"},
        {"title_template": "标题", "body_template": None},
    ],
)
def test_template_save_invalid_payload(admin_client, payload):
    resp = admin_client.put("/api/notify/template", json=payload)
    assert resp.status_code == 400, payload
    assert resp.get_json()["code"] == 1001, payload


def test_template_save_success_and_log(admin_client, app):
    payload = {
        "title_template": "  【${level}】${patient_name} 告警  ",
        "body_template": "${patient_name} ${metric_name} ${value}${unit}（${threshold_desc}）",
    }
    resp = admin_client.put("/api/notify/template", json=payload)
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["code"] == 0
    data = body["data"]
    assert data["title_template"] == "【${level}】${patient_name} 告警"  # 去首尾空白
    assert data["body_template"] == "${patient_name} ${metric_name} ${value}${unit}（${threshold_desc}）"
    assert [p["key"] for p in data["placeholders"]] == PLACEHOLDER_KEYS

    # GET 能读到刚保存的内容
    got = admin_client.get("/api/notify/template").get_json()["data"]
    assert got["title_template"] == data["title_template"]
    assert got["body_template"] == data["body_template"]

    logs = _logs(app, "UPDATE_TEMPLATE")
    assert len(logs) == 1
    assert logs[0]["target_type"] == "template"
    assert logs[0]["target_id"] == "alert"
    assert logs[0]["detail"] == "更新告警通知模板"


def test_preview_requires_admin(staff_client):
    resp = staff_client.post("/api/notify/preview", json={})
    assert resp.status_code == 403
    assert resp.get_json()["code"] == 1003


def test_preview_uses_saved_template(admin_client, app):
    resp = admin_client.post("/api/notify/preview", json={})
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["code"] == 0
    data = body["data"]
    assert set(data.keys()) == {"title", "body"}
    assert data["title"] == "【严重】示例患者 监测告警"
    assert data["body"] == (
        "患者 示例患者（301 床，心内科）的 心率 为 128 次/分，"
        "超出正常范围（心率高于 110次/分），请及时处理。"
    )
    # 预览不写操作日志
    assert _logs(app, "UPDATE_TEMPLATE") == []


def test_preview_with_draft_does_not_persist(admin_client, app):
    resp = admin_client.post(
        "/api/notify/preview",
        json={
            "title_template": "草稿：${patient_name}-${level}",
            "body_template": "${metric_name} ${value}${unit} @${time}",
        },
    )
    assert resp.status_code == 200
    data = resp.get_json()["data"]
    assert data["title"] == "草稿：示例患者-严重"
    assert data["body"].startswith("心率 128次/分 @")
    assert len(data["body"]) == len("心率 128次/分 @2026-12-25 21:00:00")

    # 草稿不落库
    saved = admin_client.get("/api/notify/template").get_json()["data"]
    assert saved["title_template"] == "【${level}】${patient_name} 监测告警"
    assert "${patient_name}" in saved["body_template"]


def test_preview_only_one_draft_field(admin_client):
    resp = admin_client.post("/api/notify/preview", json={"title_template": "仅标题 ${patient_name}"})
    assert resp.status_code == 200
    data = resp.get_json()["data"]
    assert data["title"] == "仅标题 示例患者"
    assert data["body"].startswith("患者 示例患者（301 床，心内科）")


def test_preview_time_is_now(admin_client):
    data = admin_client.post("/api/notify/preview", json={"body_template": "${time}"}).get_json()["data"]
    assert data["body"][:10] == now_str()[:10]


def test_preview_invalid_fields(admin_client):
    for payload in (
        {"title_template": 123},
        {"body_template": None},
        {"title_template": ""},
        {"body_template": "x" * 501},
        {"title_template": "未闭合 {{ 表达式"},  # 基线/修复后均返回 1001
    ):
        resp = admin_client.post("/api/notify/preview", json=payload)
        assert resp.status_code == 400, payload
        body = resp.get_json()
        assert body["code"] == 1001, payload
        assert body["data"] is None


def test_preview_uses_updated_template(admin_client):
    assert admin_client.put(
        "/api/notify/template",
        json={"title_template": "T:${level}", "body_template": "B:${patient_name}/${value}"},
    ).status_code == 200
    data = admin_client.post("/api/notify/preview", json={}).get_json()["data"]
    assert data == {"title": "T:严重", "body": "B:示例患者/128"}


def test_render_alert_message_uses_saved_template(admin_client, app):
    # 默认模板渲染（供 B 的 /api/vitals/report 生成 alerts.message）
    patient = {"name": "张伟", "bed_no": "301", "ward": "心内科"}
    with app.app_context():
        text = render_alert_message(patient, "heart_rate", 128.0, "critical", "心率高于 110次/分")
    assert text == (
        "患者 张伟（301 床，心内科）的 心率 为 128 次/分，"
        "超出正常范围（心率高于 110次/分），请及时处理。"
    )

    # 修改模板后按新模板渲染
    assert admin_client.put(
        "/api/notify/template",
        json={"title_template": "标题", "body_template": "${patient_name}-${metric_name}-${value}${unit}-${level}"},
    ).status_code == 200
    with app.app_context():
        text = render_alert_message(patient, "spo2", 90.0, "warning", "血氧饱和度低于 94%")
    assert text == "张伟-血氧饱和度-90%-预警"
