"""操作日志接口（Owner: A，G2 实现）。

路由前缀：/api/logs
待实现（G2）：
- GET /api/logs  操作日志分页查询（管理员）
"""
from flask import Blueprint

logs_bp = Blueprint("logs", __name__, url_prefix="/api/logs")
