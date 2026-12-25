"""告警规则接口（Owner: A，G2 实现）。

路由前缀：/api/rules
待实现（G2）：
- GET    /api/rules       规则列表（登录）
- POST   /api/rules       新增规则（管理员）
- PUT    /api/rules/{id}  修改规则（管理员）
- DELETE /api/rules/{id}  删除规则（管理员）
"""
from flask import Blueprint

rules_bp = Blueprint("rules", __name__, url_prefix="/api/rules")
