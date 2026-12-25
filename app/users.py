"""用户管理接口（Owner: A，G2 实现）。

路由前缀：/api/users
待实现（G2）：
- GET    /api/users       用户列表（管理员）
- DELETE /api/users/{id}  删除用户（管理员）
"""
from flask import Blueprint

users_bp = Blueprint("users", __name__, url_prefix="/api/users")
