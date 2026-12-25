"""告警接口（Owner: B，G1 空壳，由 B 填充）。

路由前缀：/api/alerts
路由（见《任务说明手册》§7.8）：
- GET  /api/alerts              告警分页查询（登录）
- POST /api/alerts/{id}/ack     处理告警（登录）
"""
from flask import Blueprint

alerts_bp = Blueprint("alerts", __name__, url_prefix="/api/alerts")
