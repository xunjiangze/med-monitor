"""全局配置（Owner: A）。

所有路径都由 BASE_DIR 推导，不依赖当前工作目录；端口、数据库路径、
密钥、设备令牌可通过环境变量覆盖（见《任务说明手册》§3.3）。
"""
import os
from pathlib import Path

# 仓库根目录（本文件所在目录）
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"


def _env_path(name: str, default: Path) -> Path:
    """读取路径类环境变量；相对路径按仓库根目录解析。"""
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    p = Path(raw).expanduser()
    if not p.is_absolute():
        p = BASE_DIR / p
    return p


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    try:
        return int(raw) if raw else default
    except ValueError:
        return default


# 数据库文件（默认 data/medical.db，可用 MEDICAL_DB_PATH 覆盖）
DB_PATH = _env_path("MEDICAL_DB_PATH", DATA_DIR / "medical.db")

# Flask Session 签名密钥（仅实验用的开发默认值，报告里注明）
SECRET_KEY = os.environ.get("MEDICAL_SECRET_KEY", "med-monitor-dev-secret-key-2026")

# 设备上报令牌（POST /api/vitals/report 的 X-Device-Token）
DEVICE_TOKEN = os.environ.get("MEDICAL_DEVICE_TOKEN", "med-sim-2026")

# Flask 监听地址与端口
HOST = os.environ.get("MEDICAL_HOST", "127.0.0.1")
PORT = _env_int("MEDICAL_PORT", 5000)

# 会话有效期（小时）
SESSION_HOURS = 2
