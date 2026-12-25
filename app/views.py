"""页面路由（Owner: A；模板分别由 C/D 提供）。

路由与访问规则见《任务说明手册》§8.1：
- `/`：未登录→/login，已登录→/dashboard；
- `/login`、`/register`：已登录→/dashboard；
- `/dashboard`、`/patients`、`/alerts`：未登录→/login；
- `/rules`、`/users`、`/logs`：未登录→/login，非管理员→/dashboard。
渲染时统一传入 user = {id, username, role, real_name}。
"""
from flask import Blueprint, redirect, render_template, url_for

from .common import get_current_user

views_bp = Blueprint("views", __name__)


def _page_user() -> dict | None:
    user = get_current_user()
    if user is None:
        return None
    return {
        "id": user["id"],
        "username": user["username"],
        "role": user["role"],
        "real_name": user["real_name"],
    }


@views_bp.get("/")
def index():
    if _page_user() is None:
        return redirect(url_for("views.login"))
    return redirect(url_for("views.dashboard"))


@views_bp.get("/login")
def login():
    if _page_user() is not None:
        return redirect(url_for("views.dashboard"))
    return render_template("login.html")


@views_bp.get("/register")
def register():
    if _page_user() is not None:
        return redirect(url_for("views.dashboard"))
    return render_template("register.html")


@views_bp.get("/dashboard")
def dashboard():
    user = _page_user()
    if user is None:
        return redirect(url_for("views.login"))
    return render_template("dashboard.html", user=user)


@views_bp.get("/patients")
def patients():
    user = _page_user()
    if user is None:
        return redirect(url_for("views.login"))
    return render_template("patients.html", user=user)


@views_bp.get("/alerts")
def alerts():
    user = _page_user()
    if user is None:
        return redirect(url_for("views.login"))
    return render_template("alerts.html", user=user)


@views_bp.get("/rules")
def rules():
    user = _page_user()
    if user is None:
        return redirect(url_for("views.login"))
    if user["role"] != "admin":
        return redirect(url_for("views.dashboard"))
    return render_template("rules.html", user=user)


@views_bp.get("/users")
def users():
    user = _page_user()
    if user is None:
        return redirect(url_for("views.login"))
    if user["role"] != "admin":
        return redirect(url_for("views.dashboard"))
    return render_template("users.html", user=user)


@views_bp.get("/logs")
def logs():
    user = _page_user()
    if user is None:
        return redirect(url_for("views.login"))
    if user["role"] != "admin":
        return redirect(url_for("views.dashboard"))
    return render_template("logs.html", user=user)
