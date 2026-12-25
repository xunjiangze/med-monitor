"""告警通知模板接口（Owner: A；漏洞基线，E 负责修复）。

路由前缀：/api/notify
待实现（G2）：
- GET  /api/notify/template  获取模板与占位符（登录）
- PUT  /api/notify/template  保存模板（管理员；v1.0-vuln 只校验类型与长度）
- POST /api/notify/preview   预览渲染（管理员；v1.0-vuln 直接 Jinja2 渲染，漏洞点）

注意：render_notification(text, ctx) 由本模块提供，B 的体征上报生成告警 message 时也会调用；
G2 按《任务说明手册》§10.2 实现为基线的 `Environment().from_string(text).render(**ctx)`。
"""
from flask import Blueprint

notify_bp = Blueprint("notify", __name__, url_prefix="/api/notify")
