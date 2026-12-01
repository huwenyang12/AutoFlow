
from sqlalchemy import Integer, String, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import mapped_column
from app.models.inspection import Base

class WorkerStatus(Base):
    """后台采集服务状态"""
    __tablename__ = "worker_status"

    id = mapped_column(Integer, primary_key=True)
    status = mapped_column(String(20), nullable=False, default="idle")
    last_started_at = mapped_column(DateTime, nullable=True)
    last_finished_at = mapped_column(DateTime, nullable=True)
    last_sync_at = mapped_column(DateTime, nullable=True)
    last_error = mapped_column(String(500), nullable=True)

class InspectionAlert(Base):
    """巡检异常告警记录"""
    __tablename__ = "inspection_alerts"
    __table_args__ = (
        UniqueConstraint("run_id", "kind", name="uq_run_alert_kind"),
    )

    id = mapped_column(Integer, primary_key=True)
    run_id = mapped_column(
        ForeignKey("inspection_runs.id"), nullable=False
    )
    kind = mapped_column(String(20), nullable=False)
    detected_at = mapped_column(DateTime, nullable=False)
    last_opened_at = mapped_column(DateTime, nullable=False)
    resolved_at = mapped_column(DateTime, nullable=True, index=True)
