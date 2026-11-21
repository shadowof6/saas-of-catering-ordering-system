# SaaS餐饮门店私域点餐营销系统

依据《需求规格说明书（V1.8）》与《任务拆解清单.md》开发。当前完成：**阶段〇（基础架构与公共能力）+ 阶段一核心（租户/开关）**。

## 工程结构

```
saas/
├── backend/            # FastAPI 后端（Python 3.9+，SQLAlchemy 2.0 异步）
│   ├── app/
│   │   ├── core/       # 配置、鉴权(JWT)、多租户上下文、Redis、异常
│   │   ├── db/         # 公共字段基类 + 多租户拦截（T0-02/03 核心）
│   │   ├── models/     # 租户、门店配置、商家账号、操作日志
│   │   ├── api/v1/     # 登录、租户管理、门店配置、日志、健康检查
│   │   ├── services/   # 操作日志服务、微信小程序模板授权/支付封装
│   │   └── workers/    # ARQ 任务队列 + 定时任务骨架（T0-05）
│   ├── tests/          # 冒烟测试（多租户隔离/自动回填/鉴权，sqlite 内存库）
│   └── scripts/        # init_platform_admin.py / e2e_check.py
├── admin-web/          # 商家 Web 后台（Vue 3 + Element Plus + Vite）
├── miniapps/
│   ├── customer/       # 顾客小程序（uni-app Vue 3）
│   └── verify/         # 商家核销小程序（uni-app Vue 3）
└── docker-compose.yml  # MySQL 8 + Redis 7 本地基础设施
```

## 阶段〇任务完成情况

| 任务 | 状态 | 实现位置 |
|---|---|---|
| T0-01 项目脚手架（4 端工程） | ✅ | backend / admin-web / miniapps/customer / miniapps/verify |
| T0-02 多租户底层框架 | ✅ | `app/db/session.py`（do_orm_execute 查询拦截 + before_flush 写入回填） |
| T0-03 公共字段规范 | ✅ | `app/db/base.py`（TenantBase / GlobalBase，tenant_id + create_time + update_time） |
| T0-04 统一鉴权体系 | ✅ | `app/core/security.py` + `app/api/deps.py`（四类角色、越权拦截） |
| T0-05 基础设施接入 | ✅ | Redis 封装（含降级）、ARQ worker 骨架、docker-compose |
| T0-06 操作日志框架 | ✅ | `app/services/operation_log.py`（显式调用 + AuditLog 依赖）+ /logs 接口 |
| T0-07 微信三方基础能力 | ✅（骨架） | `app/services/wechat/`（模板授权流程、支付 V3 下单/退款结构；RSA 签名与回调验签在阶段二补齐） |

**阶段一已完成**：T1-01 租户管理（含商家开通/关停）、T1-02 门店活动总开关（默认关闭、变更留痕）、T1-03 开关状态缓存、T1-04 子账号权限管理（`/accounts` CRUD、重置密码、不能停用自己、跨租户 404 模糊化、服务员仅核销权限 403 隔离、登录留痕、`/auth/me`；admin-web「子账号管理」页，服务员禁止登录 Web 后台）。

**阶段二已完成**：T2-01 分类 / T2-02 商品（CSV 导入导出）/ T2-03 堂食坐席（二维码）/ T2-05/06 订单（堂食/打包必选、库存扣减）/ T2-07 余额优先支付（本金/赠送分账）/ T2-08 打印队列（打包标识、断网补打）/ T2-09 订单管理。

**阶段三已完成**：T3-01 微信登录+手机号绑定（短信限流）/ T3-02 会员管理+等级+人工积分调整 / T3-03 储值套餐与入账 / T3-04 期初积分迁移（手机号自动认领）。admin-web 含会员管理/储值套餐/期初积分页面。

**阶段四已完成**：T4-01 活动分组与坐席（批量迁移）/ T4-02 活动区签到（1 小时覆盖式）/ T4-03 券类型（引用禁删）/ T4-04 券模板（继承类型）/ T4-05 消费赠券（单品/分类配置，订单完成触发）/ T4-06 活动券管理（补发/作废/过期任务）/ T4-07 顾客券中心 / T4-08 活动发布 / 核销小程序完整流程（选类型→三层校验核销→人工积分发放）。

## 快速开始

### 1. 启动基础设施

```bash
docker compose up -d   # MySQL(3306/root) + Redis(6379)
```

无 Docker 时可跳过：后端可临时用 sqlite（REDIS 不可用会自动降级）。

### 2. 启动后端

```bash
cd backend
python -m pip install -r requirements.txt
cp .env.example .env        # 按需修改 DATABASE_URL / SECRET_KEY
python scripts/init_platform_admin.py   # 建表 + 创建平台管理员 admin
uvicorn app.main:app --reload --port 8000
```

本地无 MySQL 快速验证：

```bash
DATABASE_URL="sqlite+aiosqlite:///./dev.db" python scripts/init_platform_admin.py
DATABASE_URL="sqlite+aiosqlite:///./dev.db" uvicorn app.main:app --port 8000
```

### 3. 启动商家 Web 后台

```bash
cd admin-web
npm install
npm run dev        # http://localhost:5173（已代理 /api → 8000）
```

平台管理员登录后可开通商家（自动创建店长账号 + 默认门店配置）；店长登录可看到「门店配置」页。

### 4. 小程序（uni-app）

```bash
cd miniapps/customer   # 或 miniapps/verify
npm install

# 方式一：生产构建（产物一次性生成）
npm run build:mp-weixin   # → dist/build/mp-weixin

# 方式二：开发模式（改代码自动重新编译，持续运行）
npm run dev:mp-weixin     # → dist/dev/mp-weixin
```

微信开发者工具「导入项目」，目录选择对应的 `dist/build/mp-weixin`（或 `dist/dev/mp-weixin`），AppID 选「测试号」；右上角「详情 → 本地设置」勾选「**不校验合法域名**」（本地 http 联调必须）。

`src/manifest.json` 中填入商家小程序 AppID；`src/api/request.js` 中修改 API_BASE。

## 验证

```bash
cd backend
python -m pytest tests/ -q      # 6 项冒烟：多租户隔离/回填/鉴权（无需外部服务）
python scripts/e2e_check.py     # 服务启动后运行：登录→开通→开关→留痕 全链路
```

## 已知边界（留给后续阶段）

- 微信支付 RSA 签名、回调验签未启用（`services/wechat/pay.py` 显式 NotImplementedError，密钥未配置禁止发起支付）
- 小程序 token 需接入微信登录（阶段三顾客 / 阶段五核销端角色校验）
- 生产建表使用 Alembic（开发期 DEBUG=true 自动 create_all）
- 顾客/商家账号为同一 JWT 体系，顾客 token 签发在阶段三扩展
