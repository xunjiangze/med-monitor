-- 智慧医疗数据监控与告警系统 数据库表结构（Owner: A）
-- 与《任务说明手册》§6.1 完全一致：不得增删字段名。
-- 每个连接打开后由 app/db.py 执行 PRAGMA foreign_keys = ON; 以保证级联删除生效。

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  real_name TEXT NOT NULL DEFAULT '',
  role TEXT NOT NULL DEFAULT 'staff' CHECK (role IN ('admin','staff')),
  phone TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS patients (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  gender TEXT NOT NULL CHECK (gender IN ('M','F')),
  age INTEGER NOT NULL,
  bed_no TEXT NOT NULL,
  ward TEXT NOT NULL,
  contact TEXT NOT NULL DEFAULT '',
  medical_note TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS vitals (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  patient_id INTEGER NOT NULL REFERENCES patients(id) ON DELETE CASCADE,
  heart_rate REAL NOT NULL,
  systolic REAL NOT NULL,
  diastolic REAL NOT NULL,
  spo2 REAL NOT NULL,
  temperature REAL NOT NULL,
  measured_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_vitals_patient_time ON vitals(patient_id, id DESC);

CREATE TABLE IF NOT EXISTS rules (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL UNIQUE,
  metric TEXT NOT NULL CHECK (metric IN ('heart_rate','systolic','diastolic','spo2','temperature')),
  min_value REAL,
  max_value REAL,
  level TEXT NOT NULL DEFAULT 'warning' CHECK (level IN ('warning','critical')),
  enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0,1)),
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS alerts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  patient_id INTEGER NOT NULL REFERENCES patients(id) ON DELETE CASCADE,
  vital_id INTEGER NOT NULL REFERENCES vitals(id) ON DELETE CASCADE,
  rule_id INTEGER REFERENCES rules(id) ON DELETE SET NULL,
  metric TEXT NOT NULL,
  value REAL NOT NULL,
  threshold_desc TEXT NOT NULL,
  level TEXT NOT NULL CHECK (level IN ('warning','critical')),
  message TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','acked')),
  created_at TEXT NOT NULL,
  handled_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
  handled_by_name TEXT NOT NULL DEFAULT '',
  handled_at TEXT,
  handle_note TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_alerts_status_time ON alerts(status, id DESC);
CREATE INDEX IF NOT EXISTS idx_alerts_patient ON alerts(patient_id);

CREATE TABLE IF NOT EXISTS operation_logs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER,
  username TEXT NOT NULL DEFAULT '',
  action TEXT NOT NULL,
  target_type TEXT NOT NULL DEFAULT '',
  target_id TEXT NOT NULL DEFAULT '',
  detail TEXT NOT NULL DEFAULT '',
  ip TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_logs_time ON operation_logs(id DESC);

CREATE TABLE IF NOT EXISTS settings (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
