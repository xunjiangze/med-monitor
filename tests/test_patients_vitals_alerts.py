"""B 的接口与模拟器回归测试。使用团队临时库，模拟器网络请求用替身。"""
from unittest.mock import Mock

import pytest
import requests

import config
from app import notify
from app.common import METRICS, today_str
from app.db import get_db
from simulator import simulator as sim

PATIENT = dict(name="测试甲", gender="F", age=32, bed_no="A-01", ward="测试病区")
BASE = dict(patient_id=1, heart_rate=82, systolic=128, diastolic=80, spo2=98, temperature=36.6)
MULTI = dict(heart_rate=120, systolic=170, spo2=91, temperature=38.2)
REPORT = "/api/vitals/report"
HEADERS = {"X-Device-Token": config.DEVICE_TOKEN}


def success(response):
    assert response.status_code == 200, response.get_data(as_text=True)
    body = response.get_json()
    assert body == {"code": 0, "message": "ok", "data": body["data"]}
    return body["data"]


def error(response, code=1001):
    http = {1001: 400, 1002: 401, 1003: 403, 1004: 404, 1005: 409, 1010: 400, 1500: 500}
    assert response.status_code == http[code], response.get_data(as_text=True)
    body = response.get_json()
    assert body["code"] == code and body["data"] is None and body["message"]
    return body["message"]


def report(client, **changes):
    return success(client.post(REPORT, headers=HEADERS, json={**BASE, **changes}))


def test_login_required(client):
    for verb, path in (
        ("get", "patients"), ("post", "patients"), ("get", "patients/1"),
        ("put", "patients/1"), ("delete", "patients/1"), ("get", "vitals"),
        ("get", "vitals/trend"), ("get", "dashboard"), ("get", "alerts"),
        ("post", "alerts/1/ack"),
    ):
        error(getattr(client, verb)("/api/" + path), 1002)


def test_patient_lifecycle_and_audit(staff_client, admin_client, app):
    c = staff_client
    patient = success(c.post("/api/patients", json={**PATIENT, "medical_note": "  复查  "}))
    assert patient["medical_note"] == "复查" and patient["contact"] == ""
    pid = patient["id"]
    path = f"/api/patients/{pid}"
    assert success(admin_client.get(path)) == patient
    updated = success(c.put(path, json={**PATIENT, "name": "测试乙", "age": 0}))
    assert updated["name"] == "测试乙" and updated["age"] == 0
    assert updated["medical_note"] == ""
    assert updated["created_at"] == patient["created_at"] <= updated["updated_at"]
    report(c, patient_id=pid, heart_rate=58)
    report(c, patient_id=1, spo2=92)
    assert success(c.delete(path)) is None
    for resp in (c.get(path), c.put(path, json=PATIENT), c.delete(path), c.get("/api/patients/bad")):
        error(resp, 1004)
    with app.app_context():
        db = get_db()
        for table in ("alerts", "vitals"):
            assert [r[0] for r in db.execute(f"SELECT patient_id FROM {table}")] == [1]
        logs = db.execute(
            "SELECT action, detail FROM operation_logs WHERE target_type='patient' "
            "AND target_id=? ORDER BY id", (str(pid),),
        ).fetchall()
        assert [r["action"] for r in logs] == ["CREATE_PATIENT", "UPDATE_PATIENT", "DELETE_PATIENT"]
        assert "测试乙" in logs[-1]["detail"]


def test_patient_validation(staff_client):
    c = staff_client
    for key in PATIENT:
        error(c.post("/api/patients", json={k: v for k, v in PATIENT.items() if k != key}))
    for key, values in {
        "name": [" ", "字" * 21, "测\n试", None], "gender": ["X", 1],
        "age": [-1, 121, 1.5, True, "12"], "bed_no": ["", "b" * 11],
        "ward": ["", "w" * 21], "contact": ["c" * 31], "medical_note": ["m" * 201],
    }.items():
        for value in values:
            bad = {**PATIENT, key: value}
            error(c.post("/api/patients", json=bad))
            error(c.put("/api/patients/1", json=bad))
    assert success(c.get("/api/patients"))["total"] == 3
    success(c.post("/api/patients", json={**PATIENT, "age": 120, "medical_note": "字" * 200}))


def test_search_and_paging(staff_client):
    c = staff_client
    for name in ("测试一", "测试二"):
        success(c.post("/api/patients", json={**PATIENT, "name": name, "bed_no": "B_5%"}))
    for term in ("测试", "病区", "B_5", "%", "_"):
        page = success(c.get("/api/patients", query_string={
            "keyword": term, "page": 2, "page_size": 1,
        }))
        assert page["total"] == 2 and [p["name"] for p in page["items"]] == ["测试一"]
    assert success(c.get("/api/patients?keyword=xyz")) == {"items": [], "total": 0}
    for path in ("/api/patients", "/api/alerts"):
        for qs in ("page=0", "page_size=0", "page_size=101", "page=1.5"):
            error(c.get(path + "?" + qs))
        success(c.get(path + "?page_size=100"))


def test_device_auth_and_body(client, staff_client, app):
    for c in (client, staff_client):
        error(c.post(REPORT, json=BASE), 1003)
        error(c.post(REPORT, json=BASE, headers={"X-Device-Token": "invalid-test-token"}), 1003)
    error(client.post(REPORT, headers=HEADERS, json=[]))
    error(client.post(REPORT, headers=HEADERS, data="{", content_type="application/json"), 1010)
    for pid in (True, "1", 1.5, None):
        error(client.post(REPORT, headers=HEADERS, json={**BASE, "patient_id": pid}))
    error(client.post(REPORT, headers=HEADERS, json={**BASE, "patient_id": 999}), 1004)
    assert report(client)["alerts_created"] == []
    error(client.get("/api/dashboard"), 1002)
    with app.app_context():
        assert [r[0] for r in get_db().execute("SELECT action FROM operation_logs")] == ["LOGIN"]


@pytest.mark.parametrize("metric,low,high", [
    ("heart_rate", 20, 250), ("systolic", 40, 300), ("diastolic", 20, 200),
    ("spo2", 50, 100), ("temperature", 30, 45),
])
def test_metric_limits(client, app, metric, low, high):
    missing = BASE.copy()
    del missing[metric]
    assert metric in error(client.post(REPORT, headers=HEADERS, json=missing))
    for value in (True, None, str(low), low - 1, high + 1):
        assert metric in error(client.post(REPORT, headers=HEADERS, json={**BASE, metric: value}))
    for value in (low, high):
        report(client, **{metric: value})
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM vitals").fetchone()[0] == 2


def test_valid_times_and_id_order(client, staff_client):
    c = staff_client
    for stamp in ("2026-01-01T00:00:00", "2026-02-30 11:00:00", "12:34", 1):
        error(client.post(REPORT, headers=HEADERS, json={**BASE, "measured_at": stamp}))
    for hour in (3, 2, 1):
        report(client, heart_rate=80 + hour, measured_at=f"2020-02-29 0{hour}:00:00")
    report(client, patient_id=2)
    assert len(success(c.get("/api/vitals"))) == 4
    rows = success(c.get("/api/vitals?patient_id=1&limit=2"))
    assert [v["heart_rate"] for v in rows] == [81, 82]
    for metric in METRICS:
        items = success(c.get(f"/api/vitals/trend?patient_id=1&metric={metric}&limit=2"))
        assert items == [{"measured_at": r["measured_at"], "value": r[metric]} for r in rows[::-1]]
    assert success(c.get("/api/vitals/trend?patient_id=3&metric=spo2")) == []
    for suffix in ("?limit=201", "?limit=0", "?patient_id=abc", "/trend?metric=spo2",
                   "/trend?patient_id=1", "/trend?patient_id=1&metric=age",
                   "/trend?patient_id=1&metric=spo2&limit=101"):
        error(c.get("/api/vitals" + suffix))
    for suffix in ("?patient_id=99", "/trend?patient_id=99&metric=spo2"):
        error(c.get("/api/vitals" + suffix), 1004)


def test_dashboard_and_recovery(client, staff_client):
    c = staff_client
    initial = success(c.get("/api/dashboard"))
    assert initial["summary"] == dict(patient_count=3, pending_alert_count=0,
                                      today_alert_count=0, rule_count=5)
    assert [p["id"] for p in initial["patients"]] == [1, 2, 3]
    assert all(p["latest"] is None and p["alert_level"] is None
               and p["abnormal_metrics"] == [] for p in initial["patients"])
    for heart in (60, 110):
        assert report(client, heart_rate=heart, systolic=160, temperature=37.5,
                      spo2=94, diastolic=105)["alerts_created"] == []
    result = report(client, **MULTI, measured_at="2020-01-01 00:00:00")
    assert len(result["alerts_created"]) == 4
    board = success(c.get("/api/dashboard"))
    assert board["summary"]["today_alert_count"] == board["summary"]["pending_alert_count"] == 4
    card = board["patients"][0]
    assert card["abnormal_metrics"] == ["heart_rate", "systolic", "spo2", "temperature"]
    assert card["alert_level"] == "critical" and card["latest"]["heart_rate"] == 120
    success(c.post(f"/api/alerts/{result['alerts_created'][0]}/ack", json={}))
    assert success(c.get("/api/dashboard"))["patients"][0] == card
    report(client)
    board = success(c.get("/api/dashboard"))
    assert board["summary"]["today_alert_count"] == 4
    assert board["summary"]["pending_alert_count"] == 3
    assert board["patients"][0]["abnormal_metrics"] == []
    assert board["patients"][0]["alert_level"] is None


def test_live_rule_changes_and_history(app, client, staff_client):
    with app.app_context(), get_db() as db:
        db.execute("INSERT INTO rules (name, metric, min_value, max_value, level, updated_at) "
                   "VALUES ('双边界','heart_rate',60,110,'critical','2020-01-01 00:00:00')")
    assert report(client, heart_rate=60)["alerts_created"] == []
    assert report(client, heart_rate=110)["alerts_created"] == []
    assert len(report(client, heart_rate=59)["alerts_created"]) == 2
    card = success(staff_client.get("/api/dashboard"))["patients"][0]
    assert card["abnormal_metrics"] == ["heart_rate"] and card["alert_level"] == "critical"
    with app.app_context(), get_db() as db:
        db.execute("UPDATE rules SET enabled=0 WHERE name='双边界'")
        db.execute("UPDATE alerts SET created_at='2020-01-01 00:00:00'")
    board = success(staff_client.get("/api/dashboard"))
    assert board["patients"][0]["alert_level"] == "warning"
    assert board["summary"] == dict(patient_count=3, pending_alert_count=2,
                                     today_alert_count=0, rule_count=5)
    assert len(report(client, heart_rate=59)["alerts_created"]) == 1
    with app.app_context(), get_db() as db:
        db.execute("DELETE FROM rules WHERE metric='heart_rate'")
    assert success(staff_client.get("/api/dashboard"))["patients"][0]["alert_level"] is None
    assert success(staff_client.get("/api/alerts"))["total"] == 3


def test_atomic_rollback(app, client, monkeypatch):
    original = notify.render_notification

    def interrupt(body, ctx):
        if ctx["metric_name"] == "血氧饱和度":
            raise RuntimeError("中途写入失败")
        return original(body, ctx)

    monkeypatch.setattr(notify, "render_notification", interrupt)
    resp = client.post(REPORT, headers=HEADERS, json={**BASE, **MULTI})
    assert "RuntimeError" not in error(resp, 1500)
    with app.app_context():
        for table in ("vitals", "alerts"):
            assert get_db().execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0


def test_notification_fields(client, admin_client):
    template = ("${patient_name} ${bed_no} ${ward} ${metric_name} "
                "${value}${unit} ${level} ${threshold_desc} ${time}")
    success(admin_client.put("/api/notify/template", json={
        "title_template": "通知", "body_template": template,
    }))
    report(client, heart_rate=59)
    alert = success(admin_client.get("/api/alerts"))["items"][0]
    assert alert["message"] == f"张伟 301 心内科 心率 59次/分 预警 心率低于 60次/分 {alert['created_at']}"
    assert alert["created_at"].startswith(today_str())


def test_ack_status_filters_and_logs(client, staff_client, admin_client, app):
    c = staff_client
    ids = report(client, **MULTI)["alerts_created"]
    report(client, patient_id=2, spo2=90)
    data = success(c.get("/api/alerts?patient_id=1&page=2&page_size=2"))
    assert data["total"] == 4 and [a["id"] for a in data["items"]] == ids[::-1][2:]
    assert data["items"][0]["patient_name"] == "张伟" and data["items"][0]["bed_no"] == "301"
    assert set(data["items"][0]) == set(
        "id patient_id patient_name bed_no metric value threshold_desc level message "
        "status created_at handled_by_name handled_at handle_note".split()
    )
    error(c.get("/api/alerts?status=bad"))
    error(c.get("/api/alerts?patient_id=x"))
    error(c.post("/api/alerts/999/ack", json={}), 1004)
    path = f"/api/alerts/{ids[0]}/ack"
    error(c.post(path, json={"handle_note": "字" * 201}))
    row = success(c.post(path, json={"handle_note": " 字" + "字" * 199 + " "}))
    assert row["status"] == "acked" and row["handled_by_name"] == "护士小王"
    assert row["handle_note"] == "字" * 200 and row["handled_at"]
    assert error(admin_client.post(path, json={}), 1005) == "该告警已处理"
    assert success(c.get("/api/alerts?status=acked")) == {"total": 1, "items": [row]}
    assert success(c.get("/api/alerts"))["total"] == 4
    assert success(c.get("/api/alerts?status=all"))["total"] == 5
    with app.app_context(), get_db() as db:
        assert db.execute("SELECT COUNT(*) FROM operation_logs WHERE action='ACK_ALERT'").fetchone()[0] == 1
        db.execute("UPDATE users SET real_name='' WHERE username='nurse01'")
    row = success(c.post(f"/api/alerts/{ids[1]}/ack", json={}))
    assert row["handled_by_name"] == "nurse01" and row["handle_note"] == ""


def test_plain_text_patient_data(client, staff_client):
    patient = success(staff_client.post("/api/patients", json={**PATIENT, "name": "测试{甲}"}))
    report(client, patient_id=patient["id"], temperature=39)
    row = success(staff_client.get("/api/alerts"))["items"][0]
    assert "测试{甲}" in row["message"]


def test_simulator_distribution():
    for ratio in (0, 1):
        for _ in range(100):
            row = sim.generate_sample(7, ratio)
            assert row["patient_id"] == 7 and set(row) == set(BASE)
            hr, high, low, ox, temp = (row[k] for k in METRICS)
            assert all(type(value) is int for value in (hr, high, low, ox))
            assert round(temp, 1) == temp
            if ratio == 0:
                assert 65 <= hr <= 95 and 110 <= high <= 140 and 65 <= low <= 88
                assert 95 <= ox <= 99 and 36.2 <= temp <= 37.2
            else:
                assert 45 <= hr <= 58 or 115 <= hr <= 140
                assert 165 <= high <= 185 and 95 <= low <= 110
                assert 88 <= ox <= 93 and 37.6 <= temp <= 39


@pytest.mark.parametrize("arg,value", [
    ("--interval", "0.49"), ("--interval", "nan"), ("--abnormal-ratio", "-0.1"),
    ("--abnormal-ratio", "1.01"),
])
def test_simulator_invalid_args(arg, value):
    with pytest.raises(SystemExit) as exc:
        sim.parse_args([arg, value])
    assert exc.value.code == 2


def test_simulator_empty_and_once(monkeypatch, capsys):
    fetch = Mock(return_value=[])
    monkeypatch.setattr(sim, "fetch_patients", fetch)
    assert sim.main(["--once"]) == 1
    assert "患者列表为空" in capsys.readouterr().err
    fetch.return_value = [{"id": 1, "name": "甲"}]
    post = Mock(return_value=Mock(status_code=200))
    post.return_value.json.return_value = {"code": 0, "data": {"vital_id": 8, "alerts_created": [2]}}
    monkeypatch.setattr(requests.Session, "post", post)
    assert sim.main(["--once", "--token", "test-device"]) == 0
    assert post.call_count == 1
    assert post.call_args.kwargs["headers"]["X-Device-Token"] == "test-device"
    assert post.call_args.kwargs["json"]["patient_id"] == 1
    assert "vital_id=8 alerts=[2]" in capsys.readouterr().out


def test_simulator_retry_after_network_error(monkeypatch):
    monkeypatch.setattr(sim, "fetch_patients", Mock(return_value=[{"id": 1, "name": "甲"}]))
    send = Mock(side_effect=[requests.ConnectionError(), None])
    sleep = Mock(side_effect=[None, KeyboardInterrupt()])
    monkeypatch.setattr(sim, "report_once", send)
    monkeypatch.setattr(sim.time, "sleep", sleep)
    with pytest.raises(KeyboardInterrupt):
        sim.main(["--interval", "0.5"])
    assert send.call_count == 2 and sleep.call_count == 2
    sleep.assert_called_with(0.5)


def test_integer_query_errors(staff_client):
    for path in ("patients?page=²", "alerts?patient_id=--1", "vitals?limit=--1",
                 "vitals/trend?patient_id=--1&metric=spo2"):
        error(staff_client.get("/api/" + path))


def test_default_limits_and_order(app, staff_client):
    with app.app_context(), get_db() as db:
        db.executemany(
            "INSERT INTO vitals (patient_id,heart_rate,systolic,diastolic,spo2,temperature,measured_at) "
            "VALUES (1,?,120,80,98,36.6,'2026-01-01 10:00:00')",
            [(i,) for i in range(60, 111)],
        )
    rows = success(staff_client.get("/api/vitals"))
    assert len(rows) == 50 and [r["heart_rate"] for r in rows] == list(range(110, 60, -1))
    trend = success(staff_client.get("/api/vitals/trend?patient_id=1&metric=heart_rate"))
    assert [r["value"] for r in trend] == list(range(91, 111))
