"""认证/用户/日志接口测试（Owner: A）。

G1 阶段仅包含健康检查与公共约定的基础用例；G2 完成后补齐 §12.1 要求的
注册、登录、登出、资料修改、权限、日志分页等全部用例。
"""
import re

from app.common import now_str
from app.db import get_db
from app.seed import seed_database

TIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")


def test_health(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["code"] == 0
    assert body["message"] == "ok"
    assert body["data"]["status"] == "ok"
    assert TIME_RE.match(body["data"]["time"])
    # 确认时间格式为本机本地时间（与 common.now_str 同格式即可）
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
        users_before = db.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
        patients_before = db.execute("SELECT COUNT(*) AS c FROM patients").fetchone()["c"]
        rules_before = db.execute("SELECT COUNT(*) AS c FROM rules").fetchone()["c"]

        assert users_before == 2
        assert patients_before == 3
        assert rules_before == 5

        # 再次执行种子逻辑应跳过，不产生重复数据
        assert seed_database() is False
        assert db.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"] == 2
        assert db.execute("SELECT COUNT(*) AS c FROM patients").fetchone()["c"] == 3
        assert db.execute("SELECT COUNT(*) AS c FROM rules").fetchone()["c"] == 5

        # 模板默认值就位
        keys = {
            row["key"]
            for row in db.execute("SELECT key FROM settings").fetchall()
        }
        assert keys == {"alert_template_title", "alert_template_body"}
