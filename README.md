# AutoFlow

**自动化巡检管理平台**

[![Version](https://img.shields.io/badge/version-v0.10.0-blue)](https://github.com/huwenyang12/AutoFlow/tree/v0.10.0)
[![CI](https://github.com/huwenyang12/AutoFlow/actions/workflows/ci.yml/badge.svg?branch=master)](https://github.com/huwenyang12/AutoFlow/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12-3776AB)
![FastAPI](https://img.shields.io/badge/FastAPI-backend-009688)
![Vue](https://img.shields.io/badge/Vue-3-42B883)

AutoFlow 汇总自动化巡检任务发出的反馈邮件，将报告匹配到具体执行计划。运维人员可以在一个界面查看每日执行情况、发现失败和超时，并追溯原始邮件及 PDF 报告。

## 系统预览

下列截图来自运行在本地的 AutoFlow 前端，使用模拟 API 数据。运维质量分析是巡检总览中的统计面板。

![巡检总览，展示每日状态、任务矩阵和历史趋势](docs/images/dashboard.png)

| 运维质量分析 | 巡检记录 |
| --- | --- |
| ![运维质量分析](docs/images/quality.png) | ![巡检记录](docs/images/records.png) |
| **任务配置** | **异常监控** |
| ![任务配置](docs/images/tasks.png) | ![异常监控](docs/images/alerts.png) |
| **邮件管理** | **系统运维** |
| ![邮件管理](docs/images/mails.png) | ![系统运维](docs/images/ops.png) |

<details>
<summary>登录页面</summary>

![登录页面](docs/images/login.png)

</details>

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
flowchart TB
    Browser["浏览器 · Vue 3"] --> Web["Nginx · HTTPS"]
    Web --> API["FastAPI · 查询与认证"]
    Mail["IMAP 邮箱"] --> Worker["APScheduler Worker · 采集与匹配"]
    API --> DB[("MySQL 8.0")]
    Worker --> DB
    Worker --> Files["本地 EML 与 PDF"]
    API --> Files
    Worker -. "可选 PDF 存储" .-> COS["腾讯云 COS"]
    API -. "可选 PDF 读取" .-> COS
    DB --> Backup["systemd 定时任务 · MySQL 导出与 Restic"]
    Files --> Backup
    Backup --> Repo["本地快照仓库"]
    Repo --> Monitor["宿主机备份状态采集"]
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

## 后端设计

- **独立调度**。APScheduler 定时采集邮件并检查告警，限制任务重叠执行。前端可查看 Worker 心跳及同步状态。
- **异常与质量分析**。告警跟踪失败、超时与恢复。质量分析分别计算首次明确结果成功率和最终计划成功率，并以关联邮件时间计算恢复耗时。
- **存储治理**。支持本地 PDF 完整性校验、磁盘容量保护与原始邮件清理预览，也提供可选的 COS 报告存储。

### 数据库与邮件匹配

1. MySQL 分别存储巡检任务、每日时间配置、具体执行记录与邮件记录。数据库约束保证同一配置在同一计划时刻只有一条执行记录。
2. Worker 解析邮件并以原始 EML 的 SHA-256 作为唯一键去重，将邮件时间统一为北京时间。
3. 常规匹配查找同名任务的当日计划。有效窗口从计划时刻起，到配置的超时阈值再加 30 分钟为止。只有一个候选计划时才关联，零候选和多候选均保留匹配原因供追溯。
4. 晚于当前结果的关联邮件更新执行状态，历史失败与成功邮件仍可查询。可选的超窗补跑识别由 `RETRY_MATCH_START_DATE` 控制。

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

后端测试涵盖 API、认证、邮件去重、状态匹配、异常监控、存储完整性与质量统计。测试目录位于 [backend/tests](backend/tests/)。

## Docker 部署与 CI/CD

生产环境在 Linux 上通过 Docker Compose 运行 `web`、`api` 和 `worker`，使用独立的 MySQL 服务。Nginx 提供前端和 HTTPS 入口，API 与 Worker 共用后端镜像并使用各自的启动命令。

GitHub Actions 对推送到 `feature/**` 的提交及目标为 `master` 的 PR 运行测试、前端构建和镜像构建检查。镜像发布及同步由 `master` 和 `feature/ci-cd` 的推送触发。生产部署仅由 `master` 的推送触发。

```mermaid
flowchart LR
    A["推送 master"] --> B["测试与构建"]
    B --> C["发布镜像至 GHCR"]
    C --> D["经 SSH 隧道同步至云端 Registry"]
    D --> E["校验镜像摘要并部署"]
    E --> F["健康检查"]
    F -. "检查失败" .-> G["回滚镜像版本"]
```

部署入口见 [Compose 基础配置](compose.yml)、[生产覆盖配置](compose.prod.yml)、[环境变量示例](deploy/runtime.env.example)和 [CI/CD 工作流](.github/workflows/ci.yml)。生产部署需预先配置独立数据库、邮箱、证书、镜像仓库及部署权限，宿主机配置需单独同步。

### 备份与恢复

systemd 定时运行 [备份脚本](deploy/backup-restic.sh)，将 MySQL 逻辑导出和本地 EML、PDF 写入 Restic 本地快照。系统运维页面读取宿主机采集的快照与备份状态。

[恢复演练脚本](deploy/restore-test.sh) 将快照恢复到独立目录，在临时 MySQL 容器中导入逻辑备份，并检查本地 EML 和 PDF 的 SHA-256。当前验证范围为数据库和本地文件，COS 远程对象需单独制定恢复方案。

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
