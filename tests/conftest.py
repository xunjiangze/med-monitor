"""pytest 公共 fixture（Owner: A）。

- app：每个用例独立的临时数据库（tmp_path/test.db），不污染 data/medical.db；
       建表 + 种子数据后可用。
- client：匿名 test_client。
- admin_client / staff_client：分别以 admin / nurse01 登录后的 test_client
       （依赖 G2 的 /api/auth/login；G1 阶段仅定义，供后续用例使用）。
"""
import pytest

from app import create_app
from app.db import init_db
from app.seed import seed_database


@pytest.fixture()
def app(tmp_path):
    application = create_app(
        {
            "TESTING": True,
            "DB_PATH": str(tmp_path / "test.db"),
            "SECRET_KEY": "test-secret-key",
        }
    )
    with application.app_context():
        init_db()
        seed_database()
    yield application


@pytest.fixture()
def client(app):
    return app.test_client()


def _login_client(application, username: str, password: str):
    c = application.test_client()
    resp = c.post("/api/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.get_data(as_text=True)
    body = resp.get_json()
    assert body["code"] == 0, body
    return c


@pytest.fixture()
def admin_client(app):
    return _login_client(app, "admin", "Admin@12345")


@pytest.fixture()
def staff_client(app):
    return _login_client(app, "nurse01", "Nurse@12345")
