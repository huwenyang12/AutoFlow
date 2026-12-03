
import argparse
import logging
import os
from datetime import date, datetime
from logging.handlers import RotatingFileHandler
from apscheduler.schedulers.blocking import BlockingScheduler
from app.db.session import SessionLocal
from app.collectors.mail_parser import ROOT_DIR
from app.services.inspection_service import CN_TZ
from app.services.worker_service import run_cycle
import signal

def setup_logging():
    """初始化后台日志"""
    log_dir = ROOT_DIR / "storage" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)

    file_handler = RotatingFileHandler(
        log_dir / "worker.log",
        maxBytes=5 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8"
    )

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        handlers=[file_handler, logging.StreamHandler()]
    )

def handle_sigterm(signum, frame):
    raise SystemExit(0)

def main():
    signal.signal(signal.SIGTERM, handle_sigterm)
    parser = argparse.ArgumentParser(description="AutoFlow后台调度服务")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--local-only", action="store_true")
    args = parser.parse_args()

    if args.local_only and not args.once:
        parser.error("--local-only需要与--once一起使用")

    setup_logging()
    logger = logging.getLogger(__name__)

    interval = int(os.getenv("WORKER_INTERVAL_SECONDS", "60"))
    stale = int(os.getenv("WORKER_STALE_SECONDS", "180"))
    start_date = date.fromisoformat(os.environ["MONITOR_START_DATE"])

    if interval < 1 or stale <= interval:
        raise ValueError("心跳失效时间必须大于调度间隔")

    if args.once:
        result = run_cycle(SessionLocal, start_date, args.local_only)
        return 1 if result["errors"] else 0

    scheduler = BlockingScheduler(
        timezone=CN_TZ,
        job_defaults={
            "max_instances": 1,
            "coalesce": True,
            "misfire_grace_time": 120
        }
    )

    scheduler.add_job(
        run_cycle,
        trigger="interval",
        seconds=interval,
        args=[SessionLocal, start_date],
        id="inspection_worker",
        name="巡检自动采集与异常监控",
        replace_existing=True,
        next_run_time=datetime.now(CN_TZ)
    )

    logger.info("AutoFlow后台服务启动")
    logger.info("调度间隔：%s 秒", interval)
    logger.info("监控起始日期：%s", start_date)

    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("正在关闭后台服务")
    finally:
        if scheduler.running:
            scheduler.shutdown(wait=True)
        logger.info("后台服务已停止")

    return 0

if __name__ == "__main__":
    raise SystemExit(main())
