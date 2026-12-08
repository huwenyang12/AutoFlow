# AutoFlow

**自动化巡检管理平台 · Automation Inspection Management Platform**

[![Version](https://img.shields.io/badge/version-v0.10.0-blue)](https://github.com/huwenyang12/AutoFlow/tree/v0.10.0)
[![CI](https://github.com/huwenyang12/AutoFlow/actions/workflows/ci.yml/badge.svg?branch=master)](https://github.com/huwenyang12/AutoFlow/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12-3776AB)
![FastAPI](https://img.shields.io/badge/FastAPI-backend-009688)
![Vue](https://img.shields.io/badge/Vue-3-42B883)

AutoFlow 是一个基于 FastAPI、MySQL 和 Vue 3 构建的自动化巡检管理平台，通过 IMAP 邮件采集、任务计划匹配与可视化分析，实现巡检结果的集中管理、异常监控、历史追溯和系统运维。

项目面向自动化巡检结果分散、历史邮件检索困难、异常处理过程难以追踪等场景，将原本依赖人工查阅邮件的工作整合为统一的 Web 管理平台。

## 核心功能

| 模块 | 功能 |
| --- | --- |
| 巡检总览 | 每日执行统计、状态矩阵、结果反馈率、历史趋势 |
| 巡检记录 | 多条件查询、分页、执行详情及关联邮件追溯 |
| 任务配置 | 巡检任务、执行机器、计划时间及超时阈值展示 |
| 邮件管理 | IMAP 采集、EML 解析、结果关联、SHA-256 去重 |
| 异常监控 | 执行失败、超时未反馈、异常恢复及采集服务状态 |
| 报告管理 | PDF 附件提取、预览、下载与完整性校验 |
| 运维质量 | 首次结果成功率、最终计划成功率、失败后恢复及恢复耗时 |
| 系统运维 | 磁盘容量、业务文件统计、Restic 备份状态及风险提示 |

## 系统架构

```mermaid
flowchart TD
    Browser[浏览器 / Vue 3] --> Nginx[Nginx / HTTPS]
    Nginx --> API[FastAPI]
    API --> DB[(MySQL 8.0)]
    Mail[IMAP 邮箱] --> Worker[APScheduler Worker]
    Worker --> DB
    Worker --> Storage[本地 EML / PDF]
    API --> Storage
    Worker -. 可选报告存储 .-> COS[腾讯云 COS]
    API -. 可选报告读取 .-> COS
    DB --> Backup[Restic / MySQL 逻辑备份]
    Storage --> Backup
    Backup --> Repo[本地备份仓库]
    Repo --> Monitor[Systemd 状态采集]
    Monitor --> API
```

API 服务与后台采集服务独立运行，避免定时采集任务阻塞 Web 请求。前端通过 REST API 查询数据；后台 Worker 负责邮件采集、解析、入库、计划匹配与异常检测。

## 技术栈

| 层级 | 技术 |
| --- | --- |
| 后端 | Python 3.12、FastAPI、Pydantic、SQLAlchemy、Alembic |
| 数据库 | MySQL 8.0 |
| 任务调度 | APScheduler、IMAP |
| 前端 | Vue 3、Vite、Element Plus、ECharts、Axios |
| 安全 | Session、Argon2、CSRF 防护、HTTPS |
| 存储与备份 | 本地文件、腾讯云 COS、Restic、SHA-256 |
| 工程化 | Pytest、Docker Compose、Nginx、GitHub Actions、Systemd |

## 技术亮点

- **幂等采集与入库**：利用邮件原始内容的 SHA-256 哈希及数据库唯一约束进行去重，结合事务处理降低重复导入风险。
- **巡检状态建模**：将任务、执行计划、执行记录和邮件记录分离，通过任务名称和时间窗口关联巡检结果，保留原始失败及成功邮件。
- **异常与质量分析**：跟踪失败及超时告警，区分首次明确结果和最终计划状态，基于邮件时间统计失败后恢复情况。
- **独立后台调度**：使用 APScheduler 管理采集周期，限制任务重叠执行，并记录服务心跳和异常日志。
- **存储治理**：提供本地与 COS 报告存储实现、文件哈希校验、磁盘容量保护和原始邮件清理预览。
- **数据恢复能力**：通过 Restic 保存增量文件快照和 MySQL 逻辑备份，并在隔离数据库中进行恢复与文件完整性校验。
- **工程化交付**：实现自动化测试、镜像构建、镜像传输、云端部署、健康检查和部署失败时的镜像版本回滚。

## 项目结构

```text
AutoFlow/
├── backend/
│   ├── app/
│   │   ├── api/             # REST API
│   │   ├── collectors/      # 邮件采集与解析
│   │   ├── core/            # 安全及基础模块
│   │   ├── db/              # 数据库连接
│   │   ├── models/          # SQLAlchemy 模型
│   │   ├── schemas/         # Pydantic 数据模型
│   │   ├── services/        # 核心业务服务
│   │   ├── main.py          # FastAPI 入口
│   │   └── worker.py        # 后台调度入口
│   ├── migrations/          # Alembic 数据库迁移
│   ├── scripts/             # 联调及历史数据工具
│   └── tests/               # 自动化测试
├── frontend/               # Vue 3 前端
├── deploy/                 # 部署、备份及监控脚本
├── .github/workflows/       # CI/CD 流水线
├── compose.yml
├── compose.local.yml
└── compose.prod.yml
```

## 本地开发

环境要求：Python 3.12、Node.js 24、MySQL 8.0。以下以 Windows PowerShell 为例。

### 1. 获取项目并安装依赖

```powershell
git clone https://github.com/huwenyang12/AutoFlow.git
cd AutoFlow
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend/requirements-dev.txt
```

### 2. 配置测试数据库

预先创建独立的 MySQL 测试数据库及数据库账号，在 `backend/.env` 中配置：

```dotenv
DB_HOST=127.0.0.1
DB_PORT=3306
DB_USER=autoflow_dev
DB_PASSWORD=replace_with_your_password
DB_NAME=autoflow_dev
COOKIE_SECURE=false
MONITOR_START_DATE=2026-12-01
REPORT_STORAGE_BACKEND=local
RETRY_MATCH_START_DATE=
```

`MONITOR_START_DATE` 根据本地测试日期调整。远程数据库如需 TLS，应配置可信 CA。不要使用生产数据库、邮箱或真实业务数据进行本地演示。

### 3. 初始化并启动后端

```powershell
cd backend
python -m alembic upgrade head
python -m app.manage seed
python -m app.user_manage create admin
python -m app.worker --once --local-only
python -m uvicorn app.main:app --reload --port 8000
```

创建账号时按提示输入密码。`--local-only` 模式不连接 IMAP 邮箱，可用于本地初始化和验证；无导入邮件时页面仅展示计划或空数据。

后端接口文档：<http://127.0.0.1:8000/docs>

### 4. 启动前端

另开终端，在项目根目录执行：

```powershell
cd frontend
npm ci
npm run dev
```

访问 <http://127.0.0.1:5173>，使用已创建的账号登录。

### 5. 启动邮件采集（可选）

使用专用测试邮箱，参考 `deploy/runtime.env.example` 补充本地 IMAP 配置，再从 `backend` 目录启动 Worker：

```powershell
python -m app.worker
```

## 测试与构建

后端测试：

```powershell
cd backend
python -m pytest -q
```

前端生产构建（从项目根目录执行）：

```powershell
cd frontend
npm ci
npm run build
```

v0.10.0 发布时，123 项自动化测试全部通过，涵盖 API、认证、邮件去重、状态匹配、异常监控、存储完整性与质量统计等核心逻辑。

## 部署与运维

生产环境采用 Linux、Docker Compose、Nginx 和独立 MySQL 服务。GitHub Actions 对功能分支执行测试与镜像构建，对 master 分支执行完整的发布部署流程。

```mermaid
flowchart LR
    A[Git Push] --> B[测试与构建]
    B --> C[GHCR]
    C --> D[SSH 增量传输]
    D --> E[云端 Registry]
    E --> F[Docker Compose 部署]
    F --> G[健康检查]
    G -. 失败 .-> H[镜像版本回滚]
```

部署配置参考 `compose.yml`、`compose.prod.yml` 和 `deploy/runtime.env.example`。生产部署需预先配置数据库、邮箱、证书、镜像仓库及部署权限；宿主机配置变更需单独同步，不由镜像发布自动完成。

备份采用 Systemd 定时调度、Restic 增量快照和 MySQL 逻辑导出。当前恢复验证覆盖本地 EML、PDF 和数据库，不包含 COS 远程对象；同盘备份不能替代异地灾备。

## 版本与功能状态

已发布版本：[v0.10.0](https://github.com/huwenyang12/AutoFlow/tree/v0.10.0) — 存储治理与系统运维增强。

| 能力 | 状态 |
| --- | --- |
| 巡检管理、邮件采集、质量分析、系统运维 | 已实现并部署 |
| 本地存储、Restic 增量备份及恢复验证 | 已启用 |
| COS 对象存储 | 已集成并完成测试，暂未启用 |
| 超窗补跑自动识别 | 已实现并通过测试，默认禁用 |
| EML 生命周期管理 | 仅清理预览，不自动删除 |
| 异地备份及自动快照清理 | 待完善 |

## 后续计划

- 完善失败后恢复的可视化与异常记录追溯，包括同一采集周期内失败及恢复的告警记录。
- 优化数据库索引、查询性能和长期数据管理。
- 完善异地备份、恢复策略与存储容量治理。
- 持续改进界面交互、主题一致性及可维护性。

## 数据与安全说明

项目用于自动化运维管理与工程实践。公开展示应使用模拟或经过授权且脱敏的数据，不公开实际业务邮件、巡检报告、数据库凭据、邮箱凭据、云资源密钥或生产访问地址。
