"""患者管理接口（Owner: B，G1 空壳，由 B 填充）。

路由前缀：/api/patients
路由（见《任务说明手册》§7.4）：
- GET    /api/patients       患者分页查询（登录）
- GET    /api/patients/{id}  患者详情（登录）
- POST   /api/patients       新增患者（登录）
- PUT    /api/patients/{id}  修改患者（登录）
- DELETE /api/patients/{id}  删除患者（级联删除体征与告警）（登录）
"""
from flask import Blueprint

patients_bp = Blueprint("patients", __name__, url_prefix="/api/patients")
