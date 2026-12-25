"""告警通知模板接口（Owner: A；漏洞基线，E 负责修复）。

路由前缀：/api/notify
- GET  /api/notify/template  获取模板与占位符（登录）
- PUT  /api/notify/template  保存模板（管理员；v1.0-vuln 只校验类型与长度）
- POST /api/notify/preview   预览渲染（管理员；v1.0-vuln 走 Jinja2 渲染，漏洞点）

漏洞基线说明（《任务说明手册》§10.2，实现细节以本文件代码为准）：
- 默认模板使用业务占位符 `${patient_name}` 这类写法，Jinja2 不识别，因此 `render_notification(text, ctx)`
  在基线阶段分两步：① `_replace_placeholders` 把 `${名字}` 按 ctx 替换（未识别原样保留）；② 把替换后的
  整段文本交给 `_JINJA_ENV.from_string(pre).render(**ctx)`。漏洞点在第 ② 步（`{{7*7}}`、`{% ... %}` 会被执行）。
- E 修复时（`fix/cve-2019-8341` 分支）把 `render_notification` **整段**改为：先拦截 `{{`、`{%`、`{#`（返回 1001），
  再只做 §10.4 的 `${占位符}` 白名单替换并直接返回文本，**不再调用 Jinja2**；`_replace_placeholders` 可保留复用。
- `render_notification` 同时被本模块预览接口与 `app/vitals.py` 告警生成（通过 `render_alert_message`）调用，
  两处都随本函数一起生效，无需分别修改。
- 漏洞基线阶段不得对 `{{`、`{%`、`{#` 做任何拦截或加沙箱，保持漏洞可复现。

给 B（体征上报）：生成 `alerts.message` 时请调用
    render_alert_message(patient, metric, value, level, threshold_desc)
它会读取当前保存的正文模板并渲染，返回值即 `message`。
"""
import re

from flask import Blueprint
from jinja2 import Environment, TemplateError

from .common import (
    LEVEL_LABELS,
    METRICS,
    TEMPLATE_PLACEHOLDERS,
    ApiError,
    admin_required,
    fmt_num,
    get_json_obj,
    login_required,
    now_str,
    ok,
    parse_text,
    require_field,
    write_log,
)
from .db import get_db

notify_bp = Blueprint("notify", __name__, url_prefix="/api/notify")

DEFAULT_TITLE_TEMPLATE = "【${level}】${patient_name} 监测告警"
DEFAULT_BODY_TEMPLATE = (
    "患者 ${patient_name}（${bed_no} 床，${ward}）的 ${metric_name} 为 ${value} ${unit}，"
    "超出正常范围（${threshold_desc}），请及时处理。"
)

_TITLE_KEY = "alert_template_title"
_BODY_KEY = "alert_template_body"

# 漏洞基线（v1.0-vuln）：直接使用 Jinja2 渲染不可信模板文本（E 修复时替换为安全渲染）
_JINJA_ENV = Environment()
_PLACEHOLDER_RE = re.compile(r"\$\{([a-zA-Z_][a-zA-Z0-9_]*)\}")


def _replace_placeholders(text: str, ctx: dict) -> str:
    """业务占位符 ${name} 替换（未识别的占位符原样保留）。

    默认模板使用 ${patient_name} 这类业务占位符；基线阶段这一步保证正常功能可用，
    之后整段文本仍交给 Jinja2 渲染（因此 {{7*7}} 等表达式会被执行，即漏洞点）。
    """

    def repl(m):
        key = m.group(1)
        return str(ctx[key]) if key in ctx else m.group(0)

    return _PLACEHOLDER_RE.sub(repl, text)


def render_notification(text: str, ctx: dict) -> str:
    """v1.0-vuln 基线：先替换业务占位符，再把结果当 Jinja 模板渲染（漏洞点，勿在修复前改动）。"""
    pre = _replace_placeholders(text, ctx)
    return _JINJA_ENV.from_string(pre).render(**ctx)


def build_context(patient, metric: str, value, level: str, threshold_desc: str,
                  time_str: str | None = None) -> dict:
    """构建模板渲染上下文（所有值均为 str，键与 TEMPLATE_PLACEHOLDERS 一致）。"""
    return {
        "patient_name": str(patient["name"]),
        "bed_no": str(patient["bed_no"]),
        "ward": str(patient["ward"]),
        "metric_name": METRICS[metric]["label"],
        "value": fmt_num(value),
        "unit": METRICS[metric]["unit"],
        "level": LEVEL_LABELS[level],
        "threshold_desc": str(threshold_desc),
        "time": time_str or now_str(),
    }


def get_saved_template() -> tuple[str, str]:
    """读取当前保存的标题/正文模板（缺失时回退默认值）。"""
    rows = get_db().execute(
        "SELECT key, value FROM settings WHERE key IN (?, ?)", (_TITLE_KEY, _BODY_KEY)
    ).fetchall()
    mapping = {r["key"]: r["value"] for r in rows}
    return (
        mapping.get(_TITLE_KEY, DEFAULT_TITLE_TEMPLATE),
        mapping.get(_BODY_KEY, DEFAULT_BODY_TEMPLATE),
    )


def render_alert_message(patient, metric: str, value, level: str, threshold_desc: str) -> str:
    """按当前保存的正文模板渲染告警 message（供 B 的体征上报生成告警时调用）。"""
    _, body_template = get_saved_template()
    ctx = build_context(patient, metric, value, level, threshold_desc)
    return render_notification(body_template, ctx)


def _template_payload(title: str, body: str) -> dict:
    return {
        "title_template": title,
        "body_template": body,
        "placeholders": [dict(p) for p in TEMPLATE_PLACEHOLDERS],
    }


def _template_field(data: dict, key: str) -> str:
    """校验模板字段：必填字符串，strip 后长度 1–500（v1.0-vuln 不做语法限制）。"""
    raw = require_field(data, key)
    return parse_text(raw, key, min_len=1, max_len=500)


@notify_bp.get("/template")
@login_required
def get_template():
    title, body = get_saved_template()
    return ok(_template_payload(title, body))


@notify_bp.put("/template")
@admin_required
def save_template():
    data = get_json_obj()
    title = _template_field(data, "title_template")
    body = _template_field(data, "body_template")

    db = get_db()
    db.execute(
        "INSERT INTO settings (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (_TITLE_KEY, title),
    )
    db.execute(
        "INSERT INTO settings (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (_BODY_KEY, body),
    )
    db.commit()
    write_log("UPDATE_TEMPLATE", "template", "alert", "更新告警通知模板")
    return ok(_template_payload(title, body))


def _preview_ctx() -> dict:
    """预览固定样例上下文（§7.7）。"""
    return {
        "patient_name": "示例患者",
        "bed_no": "301",
        "ward": "心内科",
        "metric_name": "心率",
        "value": "128",
        "unit": "次/分",
        "level": "严重",
        "threshold_desc": "心率高于 110次/分",
        "time": now_str(),
    }


@notify_bp.post("/preview")
@admin_required
def preview_template():
    data = get_json_obj()
    saved_title, saved_body = get_saved_template()

    if "title_template" in data:
        title_text = parse_text(data["title_template"], "title_template", min_len=1, max_len=500)
    else:
        title_text = saved_title

    if "body_template" in data:
        body_text = parse_text(data["body_template"], "body_template", min_len=1, max_len=500)
    else:
        body_text = saved_body

    ctx = _preview_ctx()
    try:
        title = render_notification(title_text, ctx)
        body = render_notification(body_text, ctx)
    except TemplateError:
        raise ApiError(1001, "模板语法错误")
    return ok({"title": title, "body": body})
