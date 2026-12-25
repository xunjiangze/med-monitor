"""体征、趋势与看板接口（Owner: B，G1 空壳，由 B 填充）。

路由前缀：/api
路由（见《任务说明手册》§7.5）：
- POST /api/vitals/report  体征上报并触发告警判定（设备令牌 X-Device-Token）
- GET  /api/vitals         体征列表（登录）
- GET  /api/vitals/trend   单指标趋势（登录）
- GET  /api/dashboard      看板汇总（登录）
"""
from flask import Blueprint

vitals_bp = Blueprint("vitals", __name__, url_prefix="/api")
