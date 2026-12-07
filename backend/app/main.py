
from fastapi import FastAPI, Depends, Request
from app.api import dashboard, tasks, runs, mails, system, monitor
from app.api import auth, reports
from app.core.security import require_user
from app.api import ops

app = FastAPI(
    title="AutoFlow 自动化巡检管理平台",
    description="自动化巡检监控、历史记录及邮件采集管理系统",
    version="1.0.0"
)

@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "private, no-store"
    return response

# 公开接口
app.include_router(system.router, prefix="/api")
app.include_router(auth.router, prefix="/api")

# 受保护的业务接口
for router in (
    dashboard.router,
    tasks.router,
    runs.router,
    mails.router,
    monitor.router,
    reports.router,
    ops.router
):
    app.include_router(
        router,
        prefix="/api",
        dependencies=[Depends(require_user)]
    )

@app.get("/", tags=["系统管理"], summary="系统首页")
def root():
    return {
        "project": "AutoFlow",
        "message": "欢迎使用自动化巡检管理平台",
        "version": app.version
    }
