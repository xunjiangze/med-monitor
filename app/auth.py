"""认证接口（Owner: A，G2 实现）。

路由前缀：/api/auth
待实现（G2）：
- POST /api/auth/register  用户注册（公开）
- POST /api/auth/login     登录并建立会话（公开）
- POST /api/auth/logout    登出（登录）
- GET  /api/auth/me        当前用户信息（登录）
- PUT  /api/auth/profile   修改本人资料/密码（登录）
"""
from flask import Blueprint

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")
