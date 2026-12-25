"""Flask 应用工厂（Owner: A）。

create_app() 完成：
- 应用配置（SECRET_KEY / DB_PATH / 会话 Cookie 属性 / 2 小时有效期）；
- JSON 中文不转义（ensure_ascii=False）；
- 注册 9 个蓝图与 /api/health；
- 注册数据库 teardown（close_db）；
- 注册统一异常处理：ApiError、/api 下的 404/405 等 HTTP 异常、未捕获异常 500。
"""
from datetime import timedelta

from flask import Flask, request
from werkzeug.exceptions import HTTPException

import config
from .common import ApiError, api_error, now_str, ok


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(
        __name__,
        template_folder=str(config.BASE_DIR / "templates"),
        static_folder=str(config.BASE_DIR / "static"),
    )
    app.config.update(
        SECRET_KEY=config.SECRET_KEY,
        DB_PATH=str(config.DB_PATH),
        SESSION_COOKIE_NAME="med_session",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=False,  # 同时支持 http/https 两种协议入口，实验环境如此设置
        PERMANENT_SESSION_LIFETIME=timedelta(hours=config.SESSION_HOURS),
    )
    if test_config:
        app.config.update(test_config)
    app.json.ensure_ascii = False

    from .db import close_db

    app.teardown_appcontext(close_db)

    # ---- 蓝图注册（共 9 个，前缀固定） ----
    from .alerts import alerts_bp
    from .auth import auth_bp
    from .logs import logs_bp
    from .notify import notify_bp
    from .patients import patients_bp
    from .rules import rules_bp
    from .users import users_bp
    from .views import views_bp
    from .vitals import vitals_bp

    app.register_blueprint(auth_bp)       # /api/auth/*
    app.register_blueprint(users_bp)      # /api/users/*
    app.register_blueprint(patients_bp)   # /api/patients/*
    app.register_blueprint(vitals_bp)     # /api/vitals/* 与 /api/dashboard
    app.register_blueprint(rules_bp)      # /api/rules/*
    app.register_blueprint(notify_bp)     # /api/notify/*
    app.register_blueprint(alerts_bp)     # /api/alerts/*
    app.register_blueprint(logs_bp)       # /api/logs
    app.register_blueprint(views_bp)      # 页面路由（无前缀）

    # ---- 健康检查（G1） ----
    @app.get("/api/health")
    def api_health():
        return ok({"status": "ok", "time": now_str()})

    # ---- 统一异常处理 ----
    @app.errorhandler(ApiError)
    def handle_api_error(err: ApiError):
        return api_error(err.code, err.message)

    @app.errorhandler(HTTPException)
    def handle_http_exception(err: HTTPException):
        if request.path.startswith("/api"):
            if err.code == 404:
                return api_error(1004, "接口不存在")
            if err.code == 405:
                return api_error(1001, "请求方法不允许", http_status=405)
            if err.code == 400:
                return api_error(1001, "请求参数不合法")
            return api_error(1001, err.description or "请求失败", http_status=err.code or 400)
        # 非 /api 路径保持 Flask 默认 HTML 错误页
        return err

    @app.errorhandler(Exception)
    def handle_unexpected_exception(err: Exception):
        if isinstance(err, HTTPException):
            return handle_http_exception(err)
        app.logger.exception("未捕获异常: %s %s", request.method, request.path)
        if request.path.startswith("/api"):
            return api_error(1500, "服务器内部错误")
        return "服务器内部错误", 500

    return app
