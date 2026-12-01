
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api import dashboard, tasks, runs, mails, system, monitor

app = FastAPI(
    title="AutoFlow 自动化巡检管理平台",
    description="自动化巡检监控、历史记录及邮件采集管理系统",
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173"
    ],
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["*"]
)

app.include_router(system.router, prefix="/api")
app.include_router(dashboard.router, prefix="/api")
app.include_router(tasks.router, prefix="/api")
app.include_router(runs.router, prefix="/api")
app.include_router(mails.router, prefix="/api")
app.include_router(monitor.router, prefix="/api")

@app.get("/", tags=["系统管理"], summary="系统首页")
def root():
    return {
        "project": "AutoFlow",
        "message": "欢迎使用自动化巡检管理平台",
        "version": app.version
    }
