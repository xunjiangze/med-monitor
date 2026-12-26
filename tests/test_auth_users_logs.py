"""认证 / 用户管理 / 操作日志接口测试（Owner: A）。

覆盖《任务说明手册》§12.1：
- 健康检查、404/405 统一响应、seed 幂等（G1 基线用例）；
- 注册（成功/大小写重名/各类非法参数/非 JSON 对象/非法 JSON）；
- 登录（成功建立会话 Cookie、错误密码与不存在用户统一 1006、缺参 1001）；
- 登出后会话失效并写 LOGOUT 日志；/api/auth/me；
- 修改资料与密码（无字段、原密码错误、改密后旧密码失效/新密码可登录）；
- 权限（staff 访问用户列表/日志 1003，匿名 1002，删除自己被拒 1003）；
- 删除用户（1004、日志快照保留且 handled_by 置 NULL、被删用户现有会话失效）；
- 用户列表分页与 keyword 模糊匹配（含 % 转义）；
- 操作日志分页、action/username/日期区间过滤及非法参数。

安全漏洞相关断言在 E 的 tests/test_security_notify.py，本文件不依赖漏洞行为。
"""
import re

import pytest

from app.common import now_str
from app.db import get_db
from app.seed import seed_database

TIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
USER_KEYS = {"id", "username", "real_name", "role", "phone", "created_at"}
LOG_KEYS = {"id", "user_id", "username", "action", "target_type", "target_id", "detail", "ip", "created_at"}


# ---------------------------------------------------------------------------
# 测试辅助
# ---------------------------------------------------------------------------
def _register(client, username="nurse02", password="Passw0rd!", real_name="护士小李",
              phone="13800000002", **extra):
    payload = {"username": username, "password": password, "real_name": real_name}
    if phone is not None:
        payload["phone"] = phone
    payload.update(extra)
    return client.post("/api/auth/register", json=payload)


def _login(client, username, password):
    return client.post("/api/auth/login", json={"username": username, "password": password})


def _db_one(app, sql, params=()):
    with app.app_context():
        return dict(get_db().execute(sql, params).fetchone())


def _db_all(app, sql, params=()):
    with app.app_context():
        return [dict(r) for r in get_db().execute(sql, params).fetchall()]


# ---------------------------------------------------------------------------
# G1 基线用例
# ---------------------------------------------------------------------------
def test_health(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["code"] == 0
    assert body["message"] == "ok"
    assert body["data"]["status"] == "ok"
    assert TIME_RE.match(body["data"]["time"])
    assert body["data"]["time"][:10] == now_str()[:10]


def test_api_404_returns_json_envelope(client):
    resp = client.get("/api/not-exist")
    assert resp.status_code == 404
    body = resp.get_json()
    assert body == {"code": 1004, "message": "接口不存在", "data": None}


def test_api_405_returns_json_envelope(client):
    resp = client.delete("/api/health")
    assert resp.status_code == 405
    body = resp.get_json()
    assert body["code"] == 1001
    assert body["data"] is None


def test_seed_is_idempotent(app):
    with app.app_context():
        db = get_db()
        assert db.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"] == 2
        assert db.execute("SELECT COUNT(*) AS c FROM patients").fetchone()["c"] == 3
        assert db.execute("SELECT COUNT(*) AS c FROM rules").fetchone()["c"] == 5

        assert seed_database() is False
        assert db.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"] == 2
        assert db.execute("SELECT COUNT(*) AS c FROM patients").fetchone()["c"] == 3
        assert db.execute("SELECT COUNT(*) AS c FROM rules").fetchone()["c"] == 5

        keys = {row["key"] for row in db.execute("SELECT key FROM settings").fetchall()}
        assert keys == {"alert_template_title", "alert_template_body"}


# ---------------------------------------------------------------------------
# 注册
# ---------------------------------------------------------------------------
def test_register_success_and_writes_log(client, app):
    resp = _register(client)
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["code"] == 0 and body["message"] == "ok"
    data = body["data"]
    assert set(data.keys()) == USER_KEYS
    assert "password_hash" not in data
    assert data["username"] == "nurse02"
    assert data["real_name"] == "护士小李"
    assert data["role"] == "staff"  # 注册只产出 staff
    assert data["phone"] == "13800000002"
    assert TIME_RE.match(data["created_at"])

    row = _db_one(app, "SELECT username, password_hash, role FROM users WHERE id = ?", (data["id"],))
    assert row["password_hash"] != "Passw0rd!"
    assert row["password_hash"].startswith("pbkdf2:sha256")
    assert row["role"] == "staff"

    log = _db_one(app, "SELECT * FROM operation_logs WHERE action = 'REGISTER' ORDER BY id DESC LIMIT 1")
    assert log["user_id"] == data["id"]
    assert log["username"] == "nurse02"
    assert log["target_type"] == "user"
    assert log["target_id"] == str(data["id"])
    assert log["detail"] == "注册用户 nurse02"


def test_register_without_phone_defaults_empty(client):
    resp = _register(client, phone=None)
    assert resp.status_code == 200
    assert resp.get_json()["data"]["phone"] == ""


def test_register_duplicate_username(client):
    assert _register(client, username="nurse01").status_code == 409
    resp = _register(client, username="nurse01")
    body = resp.get_json()
    assert body["code"] == 1005
    assert body["message"] == "用户名已存在"
    assert body["data"] is None


def test_register_duplicate_username_case_insensitive(client):
    assert _register(client, username="Test_User").status_code == 200
    resp = _register(client, username="test_user")
    assert resp.status_code == 409
    assert resp.get_json()["code"] == 1005


@pytest.mark.parametrize(
    "payload",
    [
        {"password": "Passw0rd!", "real_name": "护士"},                       # 缺 username
        {"username": "nurse02", "real_name": "护士"},                         # 缺 password
        {"username": "nurse02", "password": "Passw0rd!"},                     # 缺 real_name
        {"username": "ab", "password": "Passw0rd!", "real_name": "护士"},      # 用户名过短
        {"username": "a" * 21, "password": "Passw0rd!", "real_name": "护士"},  # 用户名过长
        {"username": "bad name", "password": "Passw0rd!", "real_name": "护士"},
        {"username": "bad-name", "password": "Passw0rd!", "real_name": "护士"},
        {"username": "护士02", "password": "Passw0rd!", "real_name": "护士"},
        {"username": 12345, "password": "Passw0rd!", "real_name": "护士"},
        {"username": "nurse02", "password": "12345", "real_name": "护士"},     # 密码过短
        {"username": "nurse02", "password": "a" * 33, "real_name": "护士"},    # 密码过长
        {"username": "nurse02", "password": 123456, "real_name": "护士"},
        {"username": "nurse02", "password": "Passw0rd!", "real_name": ""},
        {"username": "nurse02", "password": "Passw0rd!", "real_name": "护" * 21},
        {"username": "nurse02", "password": "Passw0rd!", "real_name": "护士", "phone": "1" * 21},
        {"username": "nurse02", "password": "Passw0rd!", "real_name": "护士", "phone": 138},
        {"username": "nurse02", "password": "Passw0rd!", "real_name": "护\n士"},  # 控制字符
    ],
)
def test_register_invalid_payload(client, payload):
    resp = client.post("/api/auth/register", json=payload)
    assert resp.status_code == 400
    body = resp.get_json()
    assert body["code"] == 1001
    assert body["data"] is None


def test_register_json_body_errors(client):
    # 非对象 JSON → 1001
    resp = client.post("/api/auth/register", json=["not", "an", "object"])
    assert resp.status_code == 400 and resp.get_json()["code"] == 1001
    # 非法 JSON → 1010
    resp = client.post("/api/auth/register", data="{bad", content_type="application/json")
    assert resp.status_code == 400 and resp.get_json()["code"] == 1010
    # 空请求体 → 缺少参数
    resp = client.post("/api/auth/register")
    assert resp.status_code == 400 and resp.get_json()["code"] == 1001


# ---------------------------------------------------------------------------
# 登录 / 登出 / me
# ---------------------------------------------------------------------------
def test_login_success_sets_session_cookie(client, app):
    resp = _login(client, "admin", "Admin@12345")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["code"] == 0
    data = body["data"]
    assert set(data.keys()) == USER_KEYS
    assert data["username"] == "admin"
    assert data["role"] == "admin"

    set_cookie = resp.headers.get("Set-Cookie", "")
    assert "med_session=" in set_cookie
    assert "HttpOnly" in set_cookie

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.get_json()["data"]["username"] == "admin"

    log = _db_one(app, "SELECT * FROM operation_logs WHERE action = 'LOGIN' ORDER BY id DESC LIMIT 1")
    assert log["user_id"] == data["id"]
    assert log["username"] == "admin"
    assert log["target_type"] == "user"
    assert log["detail"] == "用户登录"


def test_login_username_case_insensitive(client):
    resp = _login(client, "ADMIN", "Admin@12345")
    assert resp.status_code == 200
    assert resp.get_json()["data"]["username"] == "admin"


def test_login_wrong_password_and_unknown_user_same_error(client):
    r1 = _login(client, "admin", "wrong-password")
    r2 = _login(client, "no_such_user", "Admin@12345")
    for resp in (r1, r2):
        assert resp.status_code == 401
        body = resp.get_json()
        assert body["code"] == 1006
        assert body["message"] == "用户名或密码错误"
        assert body["data"] is None
    assert client.get("/api/auth/me").get_json()["code"] == 1002


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"username": "admin"},
        {"password": "Admin@12345"},
        {"username": "", "password": "Admin@12345"},
        {"username": "admin", "password": ""},
        {"username": 1, "password": "Admin@12345"},
        {"username": "admin", "password": 123},
    ],
)
def test_login_missing_or_invalid_params(client, payload):
    resp = client.post("/api/auth/login", json=payload)
    assert resp.status_code == 400
    assert resp.get_json()["code"] == 1001


def test_me_requires_login(client):
    resp = client.get("/api/auth/me")
    assert resp.status_code == 401
    body = resp.get_json()
    assert body == {"code": 1002, "message": "未登录或会话已失效", "data": None}


def test_logout_clears_session_and_writes_log(app, admin_client):
    # 先产生一条确认已登录的请求
    assert admin_client.get("/api/auth/me").get_json()["code"] == 0
    resp = admin_client.post("/api/auth/logout")
    assert resp.status_code == 200
    assert resp.get_json() == {"code": 0, "message": "ok", "data": None}

    # 登出后会话失效
    after = admin_client.get("/api/auth/me")
    assert after.status_code == 401 and after.get_json()["code"] == 1002
    # 未登录再登出 → 1002
    assert admin_client.post("/api/auth/logout").status_code == 401

    log = _db_one(app, "SELECT * FROM operation_logs WHERE action = 'LOGOUT' ORDER BY id DESC LIMIT 1")
    assert log["username"] == "admin"
    assert log["target_type"] == "user"
    assert log["detail"] == "用户登出"


# ---------------------------------------------------------------------------
# 修改本人资料 / 密码
# ---------------------------------------------------------------------------
def test_profile_update_name_and_phone(staff_client, app):
    resp = staff_client.put("/api/auth/profile", json={"real_name": "王护士", "phone": "13900001111"})
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["code"] == 0
    assert body["data"]["real_name"] == "王护士"
    assert body["data"]["phone"] == "13900001111"
    assert body["data"]["username"] == "nurse01"
    assert set(body["data"].keys()) == USER_KEYS

    assert staff_client.get("/api/auth/me").get_json()["data"]["real_name"] == "王护士"
    log = _db_one(app, "SELECT * FROM operation_logs WHERE action = 'UPDATE_PROFILE' ORDER BY id DESC LIMIT 1")
    assert log["username"] == "nurse01"
    assert log["detail"] == "修改个人资料"


def test_profile_no_fields_rejected(staff_client):
    resp = staff_client.put("/api/auth/profile", json={})
    assert resp.status_code == 400
    body = resp.get_json()
    assert body["code"] == 1001
    assert body["message"] == "没有可更新的字段"

    # 只传 old_password 而未传 new_password 时忽略 old_password → 仍无可更新字段
    resp = staff_client.put("/api/auth/profile", json={"old_password": "Nurse@12345"})
    assert resp.status_code == 400 and resp.get_json()["code"] == 1001


def test_profile_invalid_values(staff_client):
    for payload in (
        {"real_name": ""},
        {"real_name": "名" * 21},
        {"real_name": 123},
        {"phone": "1" * 21},
        {"phone": None},
        {"new_password": "123"},
        {"new_password": "a" * 33},
        {"new_password": 123456, "old_password": "Nurse@12345"},
    ):
        resp = staff_client.put("/api/auth/profile", json=payload)
        assert resp.status_code == 400, payload
        assert resp.get_json()["code"] == 1001, payload


def test_profile_change_password_flow(client, app):
    assert _login(client, "nurse01", "Nurse@12345").status_code == 200

    # 缺 old_password / 原密码错误 → 1001 原密码错误
    for payload in (
        {"new_password": "NewPass@123"},
        {"new_password": "NewPass@123", "old_password": ""},
        {"new_password": "NewPass@123", "old_password": "wrong"},
    ):
        resp = client.put("/api/auth/profile", json=payload)
        assert resp.status_code == 400
        body = resp.get_json()
        assert body["code"] == 1001 and body["message"] == "原密码错误"

    # 正确旧密码 → 修改成功
    resp = client.put("/api/auth/profile", json={"old_password": "Nurse@12345", "new_password": "NewPass@123"})
    assert resp.status_code == 200 and resp.get_json()["code"] == 0

    with app.app_context():
        stored = get_db().execute("SELECT password_hash FROM users WHERE username = 'nurse01'").fetchone()["password_hash"]
    assert stored != "NewPass@123" and stored.startswith("pbkdf2:sha256")

    # 原密码登录失败，新密码登录成功
    other = app.test_client()
    assert _login(other, "nurse01", "Nurse@12345").get_json()["code"] == 1006
    assert _login(other, "nurse01", "NewPass@123").status_code == 200


def test_profile_requires_login(client):
    resp = client.put("/api/auth/profile", json={"real_name": "x"})
    assert resp.status_code == 401
    assert resp.get_json()["code"] == 1002


# ---------------------------------------------------------------------------
# 用户列表 / 删除用户
# ---------------------------------------------------------------------------
def test_users_list_permissions(client, staff_client):
    assert client.get("/api/users").status_code == 401
    resp = staff_client.get("/api/users")
    assert resp.status_code == 403
    body = resp.get_json()
    assert body["code"] == 1003
    assert body["data"] is None


def test_users_list_default_and_no_password_hash(admin_client):
    resp = admin_client.get("/api/users")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["code"] == 0
    data = body["data"]
    assert data["total"] == 2
    assert [u["id"] for u in data["items"]] == sorted(u["id"] for u in data["items"])
    assert [u["username"] for u in data["items"]] == ["admin", "nurse01"]
    for item in data["items"]:
        assert set(item.keys()) == USER_KEYS
        assert "password_hash" not in item


def test_users_list_keyword_and_pagination(admin_client):
    # 匹配 username
    data = admin_client.get("/api/users?keyword=nurse").get_json()["data"]
    assert data["total"] == 1 and data["items"][0]["username"] == "nurse01"
    # 匹配 real_name（中文）
    data = admin_client.get("/api/users?keyword=管理员").get_json()["data"]
    assert data["total"] == 1 and data["items"][0]["username"] == "admin"
    # LIKE 通配符被转义：% 不应匹配全部
    data = admin_client.get("/api/users?keyword=%25").get_json()["data"]
    assert data["total"] == 0 and data["items"] == []
    # 大小写不敏感（SQLite LIKE 对 ASCII 默认不区分大小写）
    data = admin_client.get("/api/users?keyword=NURSE").get_json()["data"]
    assert data["total"] == 1

    # 分页
    p1 = admin_client.get("/api/users?page=1&page_size=1").get_json()["data"]
    p2 = admin_client.get("/api/users?page=2&page_size=1").get_json()["data"]
    assert p1["total"] == 2 and len(p1["items"]) == 1 and p1["items"][0]["username"] == "admin"
    assert p2["total"] == 2 and len(p2["items"]) == 1 and p2["items"][0]["username"] == "nurse01"
    p3 = admin_client.get("/api/users?page=3&page_size=1").get_json()["data"]
    assert p3["total"] == 2 and p3["items"] == []


@pytest.mark.parametrize("qs", ["page=0", "page=-1", "page=abc", "page_size=0", "page_size=101", "page_size=x"])
def test_users_list_invalid_pagination(admin_client, qs):
    resp = admin_client.get(f"/api/users?{qs}")
    assert resp.status_code == 400
    assert resp.get_json()["code"] == 1001


def test_delete_user_self_forbidden(admin_client, app):
    with app.app_context():
        admin_id = get_db().execute("SELECT id FROM users WHERE username = 'admin'").fetchone()["id"]
    resp = admin_client.delete(f"/api/users/{admin_id}")
    assert resp.status_code == 403
    body = resp.get_json()
    assert body["code"] == 1003
    assert body["message"] == "不能删除当前登录账号"
    assert _db_one(app, "SELECT id FROM users WHERE id = ?", (admin_id,))["id"] == admin_id


def test_delete_user_not_found(admin_client):
    resp = admin_client.delete("/api/users/9999")
    assert resp.status_code == 404
    assert resp.get_json()["code"] == 1004


def test_delete_user_success_and_log(admin_client, app):
    assert _register(app.test_client()).status_code == 200
    target = _db_one(app, "SELECT id, username FROM users WHERE username = 'nurse02'")
    resp = admin_client.delete(f"/api/users/{target['id']}")
    assert resp.status_code == 200
    assert resp.get_json() == {"code": 0, "message": "ok", "data": None}
    assert _db_all(app, "SELECT id FROM users WHERE id = ?", (target["id"],)) == []

    log = _db_one(app, "SELECT * FROM operation_logs WHERE action = 'DELETE_USER' ORDER BY id DESC LIMIT 1")
    assert log["username"] == "admin"
    assert log["target_type"] == "user"
    assert log["target_id"] == str(target["id"])
    assert log["detail"] == f"删除用户 nurse02(id={target['id']})"


def test_deleted_user_existing_session_invalid(app, admin_client):
    c = app.test_client()
    assert _register(c).status_code == 200
    assert _login(c, "nurse02", "Passw0rd!").status_code == 200
    assert c.get("/api/auth/me").get_json()["code"] == 0

    target = _db_one(app, "SELECT id FROM users WHERE username = 'nurse02'")
    assert admin_client.delete(f"/api/users/{target['id']}").get_json()["code"] == 0

    resp = c.get("/api/auth/me")
    assert resp.status_code == 401
    assert resp.get_json()["code"] == 1002
    # 会话已被清空，再访问仍为 1002
    assert c.get("/api/auth/me").status_code == 401


def test_delete_user_keeps_alert_history_snapshot(app, admin_client):
    with app.app_context():
        db = get_db()
        nurse = db.execute("SELECT id FROM users WHERE username = 'nurse01'").fetchone()
        now = now_str()
        pid = db.execute(
            "INSERT INTO patients (name, gender, age, bed_no, ward, contact, medical_note, created_at, updated_at) "
            "VALUES ('测试患者', 'M', 50, '999', '测试病区', '', '', ?, ?)",
            (now, now),
        ).lastrowid
        vid = db.execute(
            "INSERT INTO vitals (patient_id, heart_rate, systolic, diastolic, spo2, temperature, measured_at) "
            "VALUES (?, 130, 125, 82, 97, 36.6, ?)",
            (pid, now),
        ).lastrowid
        aid = db.execute(
            "INSERT INTO alerts (patient_id, vital_id, rule_id, metric, value, threshold_desc, level, message, "
            "status, created_at, handled_by, handled_by_name, handled_at, handle_note) "
            "VALUES (?, ?, NULL, 'heart_rate', 130, '心率高于 110次/分', 'critical', 'msg', 'acked', ?, ?, ?, ?, ?)",
            (pid, vid, now, nurse["id"], "护士小王", now, "已通知医生"),
        ).lastrowid
        db.commit()

    resp = admin_client.delete(f"/api/users/{nurse['id']}")
    assert resp.status_code == 200 and resp.get_json()["code"] == 0

    row = _db_one(app, "SELECT * FROM alerts WHERE id = ?", (aid,))
    assert row["handled_by"] is None  # 外键 ON DELETE SET NULL
    assert row["handled_by_name"] == "护士小王"
    assert row["handle_note"] == "已通知医生"
    assert row["handled_at"] is not None


# ---------------------------------------------------------------------------
# 操作日志
# ---------------------------------------------------------------------------
def test_logs_permissions(client, staff_client):
    assert client.get("/api/logs").status_code == 401
    resp = staff_client.get("/api/logs")
    assert resp.status_code == 403
    assert resp.get_json()["code"] == 1003


def test_logs_list_shape_and_filters(admin_client, staff_client, app):
    # admin_client 与 staff_client 登录各产生一条 LOGIN 日志
    resp = admin_client.get("/api/logs")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["code"] == 0
    data = body["data"]
    assert data["total"] == 2
    assert len(data["items"]) == 2
    for item in data["items"]:
        assert set(item.keys()) == LOG_KEYS
        assert item["action"] == "LOGIN"
        assert TIME_RE.match(item["created_at"])
    ids = [item["id"] for item in data["items"]]
    assert ids == sorted(ids, reverse=True)
    assert {item["username"] for item in data["items"]} == {"admin", "nurse01"}

    # action + username 过滤
    data = admin_client.get("/api/logs?action=LOGIN&username=admin").get_json()["data"]
    assert data["total"] == 1 and data["items"][0]["username"] == "admin"

    # 日期区间闭区间（含当天）
    today = now_str()[:10]
    data = admin_client.get(f"/api/logs?start={today}&end={today}").get_json()["data"]
    assert data["total"] == 2
    assert admin_client.get("/api/logs?end=2000-01-01").get_json()["data"]["total"] == 0
    assert admin_client.get("/api/logs?start=2999-01-01").get_json()["data"]["total"] == 0

    # 分页（id DESC）
    p1 = admin_client.get("/api/logs?page=1&page_size=1").get_json()["data"]
    p2 = admin_client.get("/api/logs?page=2&page_size=1").get_json()["data"]
    assert p1["total"] == 2 and len(p1["items"]) == 1
    assert p2["total"] == 2 and len(p2["items"]) == 1
    assert {p1["items"][0]["username"], p2["items"][0]["username"]} == {"admin", "nurse01"}
    assert p1["items"][0]["id"] > p2["items"][0]["id"]
    p3 = admin_client.get("/api/logs?page=3&page_size=1").get_json()["data"]
    assert p3["items"] == []


def test_logs_reflect_all_operations(admin_client, app):
    # 通过接口触发注册、改资料、登录、登出等动作，管理员查日志能看到
    c = app.test_client()
    assert _register(c).status_code == 200
    assert _login(c, "nurse02", "Passw0rd!").status_code == 200
    assert c.put("/api/auth/profile", json={"real_name": "新名字"}).status_code == 200
    assert c.post("/api/auth/logout").status_code == 200

    data = admin_client.get("/api/logs?username=nurse02&page_size=100").get_json()["data"]
    actions = {item["action"] for item in data["items"]}
    assert {"REGISTER", "LOGIN", "UPDATE_PROFILE", "LOGOUT"} <= actions
    reg = next(i for i in data["items"] if i["action"] == "REGISTER")
    assert reg["detail"] == "注册用户 nurse02"
    assert reg["ip"]  # IP 已记录


@pytest.mark.parametrize(
    "qs",
    [
        "action=HACK",
        "action=login",  # 区分大小写，只接受枚举
        "start=2026/12/25",
        "start=2026-13-01",
        "end=2026-02-30",
        "end=20261225",
        "page=0",
        "page_size=101",
        "page=abc",
    ],
)
def test_logs_invalid_query(admin_client, qs):
    resp = admin_client.get(f"/api/logs?{qs}")
    assert resp.status_code == 400, qs
    assert resp.get_json()["code"] == 1001, qs


@pytest.mark.parametrize(
    "qs",
    ["page=²", "page_size=²", "page=١٢", "page=--1", "page_size=-1", "page=%2B1"],
)
def test_users_and_logs_reject_malformed_pagination(admin_client, qs):
    """非 ASCII 数字（如 '²'）或带符号/空格的数字不能当成合法整数，应统一 1001 而不是 500。"""
    for path in ("/api/users", "/api/logs"):
        resp = admin_client.get(f"{path}?{qs}")
        assert resp.status_code == 400, (path, qs, resp.get_data(as_text=True))
        assert resp.get_json()["code"] == 1001, (path, qs)


@pytest.mark.parametrize(
    "qs",
    ["page=²", "page_size=²", "page=١٢", "page=--1", "page_size=-1", "page=%2B1"],
)
def test_users_and_logs_reject_malformed_pagination(admin_client, qs):
    """非 ASCII 数字（如 '²'）或带符号/空格的数字不能当成合法整数，应统一 1001 而不是 500。"""
    for path in ("/api/users", "/api/logs"):
        resp = admin_client.get(f"{path}?{qs}")
        assert resp.status_code == 400, (path, qs, resp.get_data(as_text=True))
        assert resp.get_json()["code"] == 1001, (path, qs)
