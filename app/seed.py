"""数据库初始化与种子数据（Owner: A）。

用法（在仓库根目录执行）：
    python -m app.seed            # 建库建表并写入种子数据（幂等；已有用户则跳过）
    python -m app.seed --reset    # 删除现有数据库文件后重建（会清空全部数据）

种子数据（§6.3）：
- 账号：admin / Admin@12345（管理员），nurse01 / Nurse@12345（医护人员）
- 患者 3 位、规则 5 条、通知模板默认值 2 条
"""
import argparse
import sys
from pathlib import Path

import config
from werkzeug.security import generate_password_hash

from . import create_app
from .common import now_str
from .db import get_db, init_db

DEFAULT_TITLE_TEMPLATE = "【${level}】${patient_name} 监测告警"
DEFAULT_BODY_TEMPLATE = (
    "患者 ${patient_name}（${bed_no} 床，${ward}）的 ${metric_name} 为 ${value} ${unit}，"
    "超出正常范围（${threshold_desc}），请及时处理。"
)

SEED_USERS = [
    {"username": "admin", "password": "Admin@12345", "real_name": "系统管理员", "role": "admin", "phone": "13800000000"},
    {"username": "nurse01", "password": "Nurse@12345", "real_name": "护士小王", "role": "staff", "phone": "13800000001"},
]

SEED_PATIENTS = [
    {"name": "张伟", "gender": "M", "age": 67, "bed_no": "301", "ward": "心内科", "contact": "13900000001", "medical_note": "高血压病史"},
    {"name": "李秀英", "gender": "F", "age": 72, "bed_no": "302", "ward": "心内科", "contact": "13900000002", "medical_note": "糖尿病患者"},
    {"name": "王强", "gender": "M", "age": 54, "bed_no": "303", "ward": "呼吸内科", "contact": "13900000003", "medical_note": "术后观察"},
]

SEED_RULES = [
    {"name": "心率过低", "metric": "heart_rate", "min_value": 60, "max_value": None, "level": "warning"},
    {"name": "心率过高", "metric": "heart_rate", "min_value": None, "max_value": 110, "level": "critical"},
    {"name": "血氧过低", "metric": "spo2", "min_value": 94, "max_value": None, "level": "critical"},
    {"name": "体温过高", "metric": "temperature", "min_value": None, "max_value": 37.5, "level": "warning"},
    {"name": "收缩压过高", "metric": "systolic", "min_value": None, "max_value": 160, "level": "warning"},
]

SEED_SETTINGS = {
    "alert_template_title": DEFAULT_TITLE_TEMPLATE,
    "alert_template_body": DEFAULT_BODY_TEMPLATE,
}


def seed_database() -> bool:
    """在 Flask 应用上下文内写入种子数据。

    若 users 表已有数据则不做任何写入并返回 False；写入成功返回 True。
    """
    db = get_db()
    count = db.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
    if count > 0:
        return False

    now = now_str()

    for u in SEED_USERS:
        db.execute(
            "INSERT INTO users (username, password_hash, real_name, role, phone, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                u["username"],
                generate_password_hash(u["password"], method="pbkdf2:sha256"),
                u["real_name"],
                u["role"],
                u["phone"],
                now,
            ),
        )

    for p in SEED_PATIENTS:
        db.execute(
            "INSERT INTO patients (name, gender, age, bed_no, ward, contact, medical_note, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                p["name"],
                p["gender"],
                p["age"],
                p["bed_no"],
                p["ward"],
                p["contact"],
                p["medical_note"],
                now,
                now,
            ),
        )

    for r in SEED_RULES:
        db.execute(
            "INSERT INTO rules (name, metric, min_value, max_value, level, enabled, updated_at) VALUES (?, ?, ?, ?, ?, 1, ?)",
            (r["name"], r["metric"], r["min_value"], r["max_value"], r["level"], now),
        )

    for key, value in SEED_SETTINGS.items():
        db.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (key, value))

    db.commit()
    return True


def _remove_db_files():
    """--reset 时删除数据库文件及其 SQLite 附属文件。"""
    targets = [Path(config.DB_PATH)] + [
        Path(str(config.DB_PATH) + suffix) for suffix in ("-journal", "-wal", "-shm")
    ]
    removed = False
    for p in targets:
        if p.exists():
            p.unlink()
            removed = True
            print(f"已删除旧数据库文件：{p}")
    if not removed:
        print("未发现旧数据库文件，直接初始化。")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="初始化 med-monitor 数据库并写入种子数据")
    parser.add_argument("--reset", action="store_true", help="删除现有数据库文件后重建（会清空全部数据）")
    args = parser.parse_args(argv)

    if args.reset:
        _remove_db_files()

    app = create_app()
    with app.app_context():
        init_db()
        created = seed_database()
        db = get_db()
        counts = {
            "用户": db.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"],
            "患者": db.execute("SELECT COUNT(*) AS c FROM patients").fetchone()["c"],
            "规则": db.execute("SELECT COUNT(*) AS c FROM rules").fetchone()["c"],
        }

    if created:
        print(
            "数据库初始化完成：{}，用户 {} 个、患者 {} 个、规则 {} 条。".format(
                config.DB_PATH, counts["用户"], counts["患者"], counts["规则"]
            )
        )
    else:
        print("数据库已初始化，跳过。")

    print("默认账号：")
    print("  admin    / Admin@12345   （管理员）")
    print("  nurse01  / Nurse@12345   （医护人员）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
