# 智慧医疗数据监控与告警系统 · 接口文档（API 接口表）

| 项目 | 内容 |
|---|---|
| 文档版本 | v1.0（与《任务说明手册》v1.0 §7 对齐） |
| 更新日期 | 2026-12-25 |
| 维护人 | A |
| 适用端 | 前端页面（C/D）、模拟器（B）、测试（A/B/E） |
| 访问根路径 | 同源相对路径 `/api`（本机 `http://127.0.0.1:5000`；经 Nginx 访问时为 `http(s)://<主机>/api`，前端不得写死域名端口） |

---

## 1. 通用约定

### 1.1 请求约定

- 除 `GET` 外，请求体均为 JSON：`Content-Type: application/json; charset=utf-8`。
- 字符串字段先 `strip()`；数值字段必须为 JSON 数字（`int`/`float`，不能是布尔、不能是数字字符串）；分页参数见 1.4。
- 认证方式：
  - **登录态**：浏览器 Cookie `med_session`（Flask 签名会话，HttpOnly、SameSite=Lax，有效期 2 小时），后端以 `session["uid"]` 查库识别用户；
  - **管理员**：登录用户的 `role == "admin"`；
  - **设备令牌**：仅 `POST /api/vitals/report` 使用请求头 `X-Device-Token: med-sim-2026`（以 `config.DEVICE_TOKEN` 为准），不建立用户会话。

**权限矩阵**

| 能力 | 匿名 | staff | admin | 设备令牌 |
|---|---|---|---|---|
| 注册、登录、健康检查 | 可 | 可 | 可 | — |
| 登出、/api/auth/me、修改本人资料 | 不可 | 可 | 可 | — |
| 患者查询/新增/修改/删除 | 不可 | 可 | 可 | — |
| 体征上报 `/api/vitals/report` | 不可 | 不可 | 不可 | 可 |
| 看板、体征查询、趋势 | 不可 | 可 | 可 | — |
| 告警查询、告警处理 | 不可 | 可 | 可 | — |
| 告警规则查询 | 不可 | 可 | 可 | — |
| 告警规则新增/修改/删除 | 不可 | 不可 | 可 | — |
| 通知模板查看 | 不可 | 可 | 可 | — |
| 通知模板保存、预览 | 不可 | 不可 | 可 | — |
| 用户列表、删除用户 | 不可 | 不可 | 可 | — |
| 操作日志查询 | 不可 | 不可 | 可 | — |

### 1.2 响应包与错误码

成功（HTTP 200，包括新增/删除）：

```json
{ "code": 0, "message": "ok", "data": null }
```

失败（HTTP 状态按错误码映射，`data` 恒为 `null`）：

```json
{ "code": 1003, "message": "无权限执行该操作", "data": null }
```

| code | HTTP | 含义 |
|---|---|---|
| 0 | 200 | 成功 |
| 1001 | 400 | 参数错误 / 校验失败 / 非法模板语法（修复后） |
| 1002 | 401 | 未登录或会话失效 |
| 1003 | 403 | 已登录但无权限（含设备令牌错误、删除自己等） |
| 1004 | 404 | 资源不存在 |
| 1005 | 409 | 冲突（用户名已存在、规则名重复、告警已处理等） |
| 1006 | 401 | 用户名或密码错误 |
| 1010 | 400 | JSON 请求体解析失败 |
| 1500 | 500 | 服务器内部错误 |

补充约定：

- `/api` 路径下不存在的路由返回 HTTP 404 + `{"code":1004,"message":"接口不存在"}`；方法不允许返回 HTTP 405 + `{"code":1001,"message":"请求方法不允许"}`；未捕获异常返回 HTTP 500 + `code 1500`，不向前端暴露堆栈。
- 空请求体视为 `{}`；有请求体但无法解析为 JSON 返回 `1010`；JSON 不是对象（数组、字符串、数字等）返回 `1001 请求体必须为 JSON 对象`。
- 所有 `/api` 响应 `Content-Type: application/json`，中文不转义为 `\uXXXX`。

### 1.3 时间与数值

- 时间字段一律为本机本地时间字符串 `YYYY-MM-DD HH:MM:SS`（如 `2026-12-24 19:30:00`），由服务端生成。
- 数值字段一律为 JSON 数字（非字符串）；展示用格式化规则为 `f"{float(v):g}"`（60.0→60，36.8→36.8）。

### 1.4 分页与通用校验

- 分页参数：`page` 默认 1（正整数）；`page_size` 默认 20，范围 1–100。非整数或越界统一返回 `1001 分页参数不合法`。
- 分页响应结构：`{"total": <满足条件的总数>, "items": [...]}`。
- 路径参数 `{id}` 不是整数时按 404 → `1004` 处理。
- 不存在的资源 id 返回 `1004 资源不存在`。

### 1.5 公共对象结构

**UserOut**

```json
{"id": 1, "username": "admin", "real_name": "系统管理员", "role": "admin", "phone": "13800000000", "created_at": "2026-12-24 10:00:00"}
```

> 任何接口都不返回 `password_hash`。

**PatientOut**

```json
{"id": 1, "name": "张伟", "gender": "M", "age": 67, "bed_no": "301", "ward": "心内科", "contact": "13900000001", "medical_note": "高血压病史", "created_at": "2026-12-24 10:00:00", "updated_at": "2026-12-24 10:00:00"}
```

**VitalOut**

```json
{"id": 10, "patient_id": 1, "heart_rate": 82.0, "systolic": 128.0, "diastolic": 80.0, "spo2": 98.0, "temperature": 36.6, "measured_at": "2026-12-24 19:30:00"}
```

**RuleOut**（`enabled` 为 JSON 布尔值，`min_value`/`max_value` 可为 `null`）

```json
{"id": 1, "name": "心率过低", "metric": "heart_rate", "min_value": 60.0, "max_value": null, "level": "warning", "enabled": true, "updated_at": "2026-12-24 10:00:00"}
```

**AlertOut**

```json
{"id": 5, "patient_id": 1, "patient_name": "张伟", "bed_no": "301", "metric": "heart_rate", "value": 128.0, "threshold_desc": "心率高于 110次/分", "level": "critical", "message": "患者 张伟（301 床，心内科）的心率 为 128 次/分，超出正常范围（心率高于 110次/分），请及时处理。", "status": "pending", "created_at": "2026-12-24 19:30:05", "handled_by_name": "", "handled_at": null, "handle_note": ""}
```

**LogOut**

```json
{"id": 12, "user_id": 1, "username": "admin", "action": "UPDATE_TEMPLATE", "target_type": "template", "target_id": "alert", "detail": "更新告警通知模板", "ip": "127.0.0.1", "created_at": "2026-12-24 19:20:00"}
```

---

## 2. 接口总表（27 个）

| # | 接口功能 | 方法 | URI | 权限 | 负责人 |
|---|---|---|---|---|---|
| 1 | 健康检查 | GET | `/api/health` | 公开 | A |
| 2 | 用户注册 | POST | `/api/auth/register` | 公开 | A |
| 3 | 登录并建立会话 | POST | `/api/auth/login` | 公开 | A |
| 4 | 登出 | POST | `/api/auth/logout` | 登录 | A |
| 5 | 当前用户信息 | GET | `/api/auth/me` | 登录 | A |
| 6 | 修改本人资料/密码 | PUT | `/api/auth/profile` | 登录 | A |
| 7 | 用户列表 | GET | `/api/users` | 管理员 | A |
| 8 | 删除用户 | DELETE | `/api/users/{id}` | 管理员 | A |
| 9 | 患者分页查询 | GET | `/api/patients` | 登录 | B |
| 10 | 患者详情 | GET | `/api/patients/{id}` | 登录 | B |
| 11 | 新增患者 | POST | `/api/patients` | 登录 | B |
| 12 | 修改患者 | PUT | `/api/patients/{id}` | 登录 | B |
| 13 | 删除患者（级联） | DELETE | `/api/patients/{id}` | 登录 | B |
| 14 | 体征上报 + 告警判定 | POST | `/api/vitals/report` | 设备令牌 | B |
| 15 | 体征列表 | GET | `/api/vitals` | 登录 | B |
| 16 | 单指标趋势 | GET | `/api/vitals/trend` | 登录 | B |
| 17 | 看板汇总 | GET | `/api/dashboard` | 登录 | B |
| 18 | 规则列表 | GET | `/api/rules` | 登录 | A |
| 19 | 新增规则 | POST | `/api/rules` | 管理员 | A |
| 20 | 修改规则 | PUT | `/api/rules/{id}` | 管理员 | A |
| 21 | 删除规则 | DELETE | `/api/rules/{id}` | 管理员 | A |
| 22 | 获取通知模板与占位符 | GET | `/api/notify/template` | 登录 | A |
| 23 | 保存通知模板 | PUT | `/api/notify/template` | 管理员 | A |
| 24 | 预览渲染结果（漏洞点） | POST | `/api/notify/preview` | 管理员 | A / E |
| 25 | 告警分页查询 | GET | `/api/alerts` | 登录 | B |
| 26 | 处理告警 | POST | `/api/alerts/{id}/ack` | 登录 | B |
| 27 | 操作日志分页查询 | GET | `/api/logs` | 管理员 | A |

---

## 3. 接口详情

### 3.1 健康检查

#### 1. 健康检查 `GET /api/health`

- 权限：公开；功能：确认服务可访问。
- 入口参数：无。
- 输出参数 data：`{"status": "ok", "time": "2026-12-24 19:00:00"}`。
- 错误码：无特殊业务错误。

### 3.2 认证

#### 2. 用户注册 `POST /api/auth/register`

- 权限：公开；功能：注册医护人员账号（角色固定 `staff`）。
- 入口参数（Body）：

| 名称 | 类型 | 必填 | 说明 |
|---|---|---|---|
| username | string | 是 | 3–20 位，`^[A-Za-z0-9_]{3,20}$`；不区分大小写查重，保存原样 |
| password | string | 是 | 6–32 位 |
| real_name | string | 是 | 1–20 字符 |
| phone | string | 否 | ≤20 字符，缺省 `""` |

- 输出参数 data：`UserOut`。
- 错误码：1001 参数不合法；1005 用户名已存在。
- 日志：`REGISTER`（target_type=`user`，target_id=新用户 id，detail=`注册用户 <username>`）。

#### 3. 登录并建立会话 `POST /api/auth/login`

- 权限：公开；功能：校验账号密码，建立签名 Cookie 会话。
- 入口参数（Body）：

| 名称 | 类型 | 必填 | 说明 |
|---|---|---|---|
| username | string | 是 | 用户名 |
| password | string | 是 | 密码 |

- 处理：先 `session.clear()` 防会话固定，再写入 `uid`、`username`、`role` 并设 `session.permanent = True`。
- 输出参数 data：`UserOut`。
- 错误码：1001 缺少参数；1006 用户名或密码错误（用户不存在与密码错误统一提示）。
- 日志：`LOGIN`（target_type=`user`，target_id=用户 id，detail=`用户登录`）。

#### 4. 登出 `POST /api/auth/logout`

- 权限：登录；功能：记录日志后清除会话。
- 入口参数：无请求体。
- 输出参数 data：`null`。
- 错误码：1002。
- 日志：`LOGOUT`（target_type=`user`，target_id=用户 id，detail=`用户登出`）。

#### 5. 当前用户信息 `GET /api/auth/me`

- 权限：登录；功能：返回当前登录用户（每次按 `session["uid"]` 查库，用户被删除则返回 1002）。
- 入口参数：无。
- 输出参数 data：`UserOut`。
- 错误码：1002。

#### 6. 修改本人资料/密码 `PUT /api/auth/profile`

- 权限：登录；功能：修改本人姓名、电话、密码。
- 入口参数（Body，字段均可选但至少传一个有效字段）：

| 名称 | 类型 | 必填 | 说明 |
|---|---|---|---|
| real_name | string | 否 | 1–20 字符 |
| phone | string | 否 | ≤20 字符 |
| old_password | string | 条件 | 传 `new_password` 时必填 |
| new_password | string | 否 | 6–32 位；必须同时传 `old_password` 且校验通过，否则 1001 `原密码错误` |

- 规则：不传 `new_password` 时忽略 `old_password`；未传任何可更新字段返回 1001 `没有可更新的字段`。
- 输出参数 data：更新后的 `UserOut`。
- 错误码：1001；1002。
- 日志：`UPDATE_PROFILE`（target_type=`user`，target_id=用户 id，detail=`修改个人资料`）。

### 3.3 用户管理

#### 7. 用户列表 `GET /api/users`

- 权限：管理员；功能：分页查询用户（不返回 `password_hash`）。
- 入口参数（Query）：`page`（默认 1）、`page_size`（默认 20，1–100）、`keyword`（可选，按 username 或 real_name 模糊匹配）。
- 排序：`id ASC`。
- 输出参数 data：`{"total": 2, "items": [UserOut, ...]}`。
- 错误码：1001 分页/参数不合法；1002；1003。

#### 8. 删除用户 `DELETE /api/users/{id}`

- 权限：管理员；功能：删除指定用户。
- 入口参数（Path）：`id` 整数。
- 规则：不能删除当前登录自己 → 1003 `不能删除当前登录账号`；用户已处理过的告警保留 `handled_by_name`/`handle_note`/`handled_at`，`alerts.handled_by` 置 NULL。
- 输出参数 data：`null`。
- 错误码：1002；1003；1004。
- 日志：`DELETE_USER`（target_type=`user`，target_id=被删用户 id，detail=`删除用户 <username>(id=<id>)`）。

### 3.4 患者管理

#### 9. 患者分页查询 `GET /api/patients`

- 权限：登录；功能：分页查询患者。
- 入口参数（Query）：`page`（默认 1）、`page_size`（默认 20）、`keyword`（可选，匹配 name / bed_no / ward，参数化 LIKE `%kw%`）。
- 排序：`id DESC`。
- 输出参数 data：`{"total": 3, "items": [PatientOut, ...]}`。
- 错误码：1001；1002。

#### 10. 患者详情 `GET /api/patients/{id}`

- 权限：登录；功能：查看单个患者。
- 入口参数（Path）：`id` 整数。
- 输出参数 data：`PatientOut`。
- 错误码：1002；1004。

#### 11. 新增患者 `POST /api/patients`

- 权限：登录；功能：录入患者。
- 入口参数（Body）：

| 名称 | 类型 | 必填 | 说明 |
|---|---|---|---|
| name | string | 是 | 1–20 字符 |
| gender | string | 是 | `M` 或 `F` |
| age | number | 是 | 0–120 的整数 |
| bed_no | string | 是 | 1–10 字符 |
| ward | string | 是 | 1–20 字符 |
| contact | string | 否 | ≤30 字符，缺省 `""` |
| medical_note | string | 否 | ≤200 字符，缺省 `""` |

- 输出参数 data：`PatientOut`（含 `created_at`、`updated_at`）。
- 错误码：1001；1002。
- 日志：`CREATE_PATIENT`（target_type=`patient`，target_id=患者 id，detail=`新增患者 <name>`）。

#### 12. 修改患者 `PUT /api/patients/{id}`

- 权限：登录；功能：修改患者信息。
- 入口参数（Path：`id`；Body）：同序号 11（`name`、`gender`、`age`、`bed_no`、`ward` 必填；`contact`、`medical_note` 可省略视为 `""`）。
- 输出参数 data：`PatientOut`（`updated_at` 更新为当前时间）。
- 错误码：1001；1002；1004。
- 日志：`UPDATE_PATIENT`（detail=`修改患者 <name>(id=<id>)`）。

#### 13. 删除患者 `DELETE /api/patients/{id}`

- 权限：登录；功能：删除患者并级联删除其体征与告警（依赖外键 `PRAGMA foreign_keys=ON`）。
- 入口参数（Path）：`id` 整数。
- 输出参数 data：`null`。
- 错误码：1002；1004。
- 日志：`DELETE_PATIENT`（detail=`删除患者 <原姓名>(id=<id>)`）。

### 3.5 体征、趋势与看板

#### 14. 体征上报 + 告警判定 `POST /api/vitals/report`

- 权限：设备令牌（Header `X-Device-Token`）；功能：写入一条体征，并按启用规则生成告警。
- 入口参数：

| 位置 | 名称 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| Header | X-Device-Token | string | 是 | 与 `config.DEVICE_TOKEN` 一致，否则 1003 `设备令牌无效` |
| Body | patient_id | number | 是 | 患者 id，必须存在，否则 1004 |
| Body | heart_rate | number | 是 | 20–250（次/分） |
| Body | systolic | number | 是 | 40–300（mmHg） |
| Body | diastolic | number | 是 | 20–200（mmHg） |
| Body | spo2 | number | 是 | 50–100（%） |
| Body | temperature | number | 是 | 30–45（℃） |
| Body | measured_at | string | 否 | 省略取服务端当前时间；提供则须匹配 `^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$` |

- 处理顺序：插入 `vitals` → 查询 `rules WHERE enabled=1` 逐条判断（`value < min_value` 或 `value > max_value` 触发，等于边界不触发）→ 每条触发规则插入 `alerts`（`status='pending'`、`threshold_desc` 按 §5.5 格式、`level` 取规则级别、`message` 用当前模板渲染）→ 提交事务。
- 输出参数 data：`{"vital_id": 21, "alerts_created": [5, 6]}`（无触发时 `[]`）。
- 错误码：1001 字段缺失/越界/时间格式错误；1003 设备令牌无效；1004 患者不存在；1010 JSON 解析失败。
- 日志：不写操作日志。

#### 15. 体征列表 `GET /api/vitals`

- 权限：登录；功能：按患者查询体征，倒序。
- 入口参数（Query）：`patient_id`（可选整数）、`limit`（默认 50，1–200，越界 1001）。
- 排序：`id DESC`。
- 输出参数 data：`[VitalOut, ...]`。
- 错误码：1001 `limit`/`patient_id` 非法；1002；1004 传了 `patient_id` 但患者不存在。

#### 16. 单指标趋势 `GET /api/vitals/trend`

- 权限：登录；功能：取某患者某指标最近 N 条，按时间升序返回供折线图使用。
- 入口参数（Query）：

| 名称 | 类型 | 必填 | 说明 |
|---|---|---|---|
| patient_id | number | 是 | 整数，患者须存在（否则 1004） |
| metric | string | 是 | `heart_rate`/`systolic`/`diastolic`/`spo2`/`temperature` |
| limit | number | 否 | 默认 20，1–100 |

- 处理：按 `id DESC` 取最近 `limit` 条后反转为升序。
- 输出参数 data：`[{"measured_at": "2026-12-24 19:30:00", "value": 82.0}, ...]`。
- 错误码：1001；1002；1004。

#### 17. 看板汇总 `GET /api/dashboard`

- 权限：登录；功能：一次返回统计卡片与患者最新体征。
- 入口参数：无。
- 输出参数 data：

```json
{
  "summary": {"patient_count": 3, "pending_alert_count": 2, "today_alert_count": 7, "rule_count": 5},
  "patients": [
    {
      "id": 1, "name": "张伟", "gender": "M", "age": 67, "bed_no": "301", "ward": "心内科",
      "latest": {"heart_rate": 82.0, "systolic": 128.0, "diastolic": 80.0, "spo2": 98.0, "temperature": 36.6, "measured_at": "2026-12-24 19:30:00"},
      "abnormal_metrics": [],
      "alert_level": null
    }
  ]
}
```

- 口径：
  - `summary`：患者总数；`pending` 告警总数；`created_at` 以当天 `YYYY-MM-DD` 开头的告警数；`enabled=1` 的规则数；
  - `patients` 按 `id ASC`；`latest` 取该患者最新一条体征，无数据为 `null`；
  - `abnormal_metrics`：用 `latest` 对全部启用规则判定得到的指标 key 列表（去重，按 `heart_rate, systolic, diastolic, spo2, temperature` 顺序）；
  - `alert_level`：触发规则中最高级别（`critical` > `warning`），无触发为 `null`。
- 错误码：1002。

### 3.6 告警规则

#### 18. 规则列表 `GET /api/rules`

- 权限：登录；功能：返回全部规则（不分页）。
- 入口参数：无。
- 排序：`id ASC`。
- 输出参数 data：`[RuleOut, ...]`。
- 错误码：1002。

#### 19. 新增规则 `POST /api/rules`

- 权限：管理员；功能：新增阈值规则。
- 入口参数（Body）：

| 名称 | 类型 | 必填 | 说明 |
|---|---|---|---|
| name | string | 是 | 1–30 字符且唯一 |
| metric | string | 是 | 5 个指标枚举之一 |
| min_value | number\|null | 否 | 下限；与 `max_value` 至少一个非空；都非空时 `min_value < max_value` |
| max_value | number\|null | 否 | 上限 |
| level | string | 是 | `warning` 或 `critical` |
| enabled | boolean | 否 | 缺省 `true`；传值必须是 JSON 布尔 |

- 输出参数 data：`RuleOut`。
- 错误码：1001；1003；1005 `规则名称已存在`。
- 日志：`CREATE_RULE`（target_type=`rule`，target_id=规则 id，detail=`新增规则 <name>`）。

#### 20. 修改规则 `PUT /api/rules/{id}`

- 权限：管理员；功能：修改规则全部字段。
- 入口参数：Path `id`；Body 同序号 19，但**全部字段必填**（含 `enabled`）；重名（且不是自己）返回 1005；不存在 1004。
- 输出参数 data：`RuleOut`（`updated_at` 更新）。
- 错误码：1001；1003；1004；1005。
- 日志：`UPDATE_RULE`（detail=`修改规则 <name>(id=<id>)`）。

#### 21. 删除规则 `DELETE /api/rules/{id}`

- 权限：管理员；功能：删除规则；历史告警保留且 `rule_id` 置 NULL。
- 入口参数（Path）：`id` 整数。
- 输出参数 data：`null`。
- 错误码：1003；1004。
- 日志：`DELETE_RULE`（detail=`删除规则 <name>(id=<id>)`，删除前查 name）。

### 3.7 告警通知模板（漏洞点）

#### 22. 获取通知模板与占位符 `GET /api/notify/template`

- 权限：登录；功能：返回当前保存的模板及可用占位符。
- 入口参数：无。
- 输出参数 data：

```json
{
  "title_template": "【${level}】${patient_name} 监测告警",
  "body_template": "患者 ${patient_name}（${bed_no} 床，${ward}）的 ${metric_name} 为 ${value} ${unit}，超出正常范围（${threshold_desc}），请及时处理。",
  "placeholders": [
    {"key": "patient_name", "desc": "患者姓名"},
    {"key": "bed_no", "desc": "床号"},
    {"key": "ward", "desc": "病区"},
    {"key": "metric_name", "desc": "指标中文名"},
    {"key": "value", "desc": "指标值"},
    {"key": "unit", "desc": "单位"},
    {"key": "level", "desc": "级别中文"},
    {"key": "threshold_desc", "desc": "阈值描述"},
    {"key": "time", "desc": "当前时间"}
  ]
}
```

- 错误码：1002。

#### 23. 保存通知模板 `PUT /api/notify/template`

- 权限：管理员；功能：保存告警通知标题/正文模板到 `settings`。
- 入口参数（Body）：

| 名称 | 类型 | 必填 | 说明 |
|---|---|---|---|
| title_template | string | 是 | 去首尾空白后长度 1–500 |
| body_template | string | 是 | 去首尾空白后长度 1–500 |

- 说明：`v1.0-vuln` 只校验类型与长度，不禁止 Jinja 语法（漏洞基线）；`v1.1-fixed` 额外禁止 `{{`、`{%`、`{#`，命中返回 1001 `模板中不得包含模板引擎语法（{{、{%、{#）` 且不写库。
- 输出参数 data：与序号 22 相同的结构。
- 错误码：1001；1002；1003。
- 日志：`UPDATE_TEMPLATE`（target_type=`template`，target_id=`alert`，detail=`更新告警通知模板`）。

#### 24. 预览渲染结果 `POST /api/notify/preview`

- 权限：管理员；功能：用样例上下文渲染标题/正文草稿。
- 入口参数（Body）：`title_template`（string，可选）、`body_template`（string，可选）；省略的字段取数据库当前保存值；传入的草稿不落库。
- 处理：用预览固定样例上下文分别渲染 title/body：

| 占位符 | 样例值 |
|---|---|
| patient_name | 示例患者 |
| bed_no | 301 |
| ward | 心内科 |
| metric_name | 心率 |
| value | 128 |
| unit | 次/分 |
| level | 严重 |
| threshold_desc | 心率高于 110次/分 |
| time | 当前时间 `now_str()` |

- 说明（漏洞基线实现，v1.0-vuln）：默认模板用 `${占位符}` 写法，Jinja2 本身不识别，因此 `app/notify.py` 的 `render_notification` 实际分两步——先把 `${名字}` 按上下文替换（未识别的原样保留），再把整段文本交给 Jinja2 `Environment().from_string(text).render(**ctx)` 渲染；漏洞点在第 2 步。对外行为不变：默认模板正常替换，`{{7*7}}` 返回 `49`。
- 修复后（v1.1-fixed）：`render_notification` 整段替换为——先拦截 `{{`/`{%`/`{#`（返回 1001），再只做 `${占位符}` 白名单替换，不再调用 Jinja2；预览与告警 `message` 生成共用该函数，改一处两处生效。
- 输出参数 data：`{"title": "...", "body": "..."}`。
- 错误码：1001（长度/类型非法、修复后的非法语法）；1002；1003；1010。
- 日志：不写操作日志。

### 3.8 告警

#### 25. 告警分页查询 `GET /api/alerts`

- 权限：登录；功能：按状态/患者分页查询告警。
- 入口参数（Query）：

| 名称 | 类型 | 必填 | 说明 |
|---|---|---|---|
| status | string | 否 | `pending`（默认）/`acked`/`all`，非法 1001 |
| patient_id | number | 否 | 整数，可选 |
| page | number | 否 | 默认 1 |
| page_size | number | 否 | 默认 20，1–100 |

- 排序：`a.id DESC`；`AlertOut.patient_name` / `bed_no` 由 `patients` 联表取得。
- 输出参数 data：`{"total": 3, "items": [AlertOut, ...]}`。
- 错误码：1001；1002。

#### 26. 处理告警 `POST /api/alerts/{id}/ack`

- 权限：登录；功能：将待处理告警标记为已处理。
- 入口参数：Path `id`；Body：

| 名称 | 类型 | 必填 | 说明 |
|---|---|---|---|
| handle_note | string | 否 | 处理备注，≤200 字符，缺省 `""` |

- 写入：`status='acked'`、`handled_by`=当前用户 id、`handled_by_name`=当前用户 `real_name`（为空用 `username`）、`handled_at=now_str()`、`handle_note`。
- 输出参数 data：更新后的 `AlertOut`。
- 错误码：1001；1002；1004 告警不存在；1005 `该告警已处理`。
- 日志：`ACK_ALERT`（target_type=`alert`，target_id=告警 id，detail=`处理告警(id=<id>)：<handle_note>`）。

### 3.9 操作日志

#### 27. 操作日志分页查询 `GET /api/logs`

- 权限：管理员；功能：按条件分页查询操作日志。
- 入口参数（Query）：

| 名称 | 类型 | 必填 | 说明 |
|---|---|---|---|
| page | number | 否 | 默认 1 |
| page_size | number | 否 | 默认 20，1–100 |
| action | string | 否 | 见 §4.3 的 13 个动作枚举之一，非法 1001 |
| username | string | 否 | 按 username 模糊匹配 |
| start | string | 否 | `YYYY-MM-DD`，`substr(created_at,1,10) >= start` |
| end | string | 否 | `YYYY-MM-DD`，`substr(created_at,1,10) <= end` |

- 排序：`id DESC`。
- 输出参数 data：`{"total": 0, "items": [LogOut, ...]}`。
- 错误码：1001（分页/日期格式/action 非法）；1002；1003。

---

## 4. 字典与枚举

### 4.1 指标（`common.METRICS`）

| key | 中文名 | 单位 |
|---|---|---|
| heart_rate | 心率 | 次/分 |
| systolic | 收缩压 | mmHg |
| diastolic | 舒张压 | mmHg |
| spo2 | 血氧饱和度 | % |
| temperature | 体温 | ℃ |

### 4.2 告警级别（`common.LEVEL_LABELS`）

| key | 中文 |
|---|---|
| warning | 预警 |
| critical | 严重 |

**阈值描述固定格式**（数值用 `f"{float(v):g}"`）：

- 仅下限：`{label}低于 {min}{unit}`，如 `心率低于 60次/分`
- 仅上限：`{label}高于 {max}{unit}`，如 `心率高于 110次/分`
- 同时有上下限：`{label}不在 [{min}, {max}] {unit} 范围内`

### 4.3 操作日志动作（`common.LOG_ACTIONS`，不可自造）

| action | 触发时机 | target_type | detail 示例 |
|---|---|---|---|
| REGISTER | 注册成功 | user | 注册用户 test01 |
| LOGIN | 登录成功 | user | 用户登录 |
| LOGOUT | 登出 | user | 用户登出 |
| UPDATE_PROFILE | 修改本人资料/密码 | user | 修改个人资料 |
| DELETE_USER | 管理员删除用户 | user | 删除用户 nurse01(id=3) |
| CREATE_PATIENT | 新增患者 | patient | 新增患者 张伟 |
| UPDATE_PATIENT | 修改患者 | patient | 修改患者 张伟(id=1) |
| DELETE_PATIENT | 删除患者 | patient | 删除患者 张伟(id=1) |
| CREATE_RULE | 新增规则 | rule | 新增规则 心率过高 |
| UPDATE_RULE | 修改规则 | rule | 修改规则 心率过高(id=3) |
| DELETE_RULE | 删除规则 | rule | 删除规则 心率过高(id=3) |
| UPDATE_TEMPLATE | 保存通知模板 | template | 更新告警通知模板 |
| ACK_ALERT | 处理告警 | alert | 处理告警(id=5)：已通知医生 |

> 设备体征上报、预览模板不写操作日志。

### 4.4 模板占位符（9 个，顺序固定）

`${patient_name}` `${bed_no}` `${ward}` `${metric_name}` `${value}` `${unit}` `${level}` `${threshold_desc}` `${time}`

---

## 5. 变更记录

| 版本 | 日期 | 说明 | 维护人 |
|---|---|---|---|
| v1.0 | 2026-12-25 | G1 初版：与《任务说明手册》v1.0 §7 对齐，覆盖全部 27 个接口、公共结构与错误码 | A |
