
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, JSON, String, Text, Time, UniqueConstraint, Index
from sqlalchemy.dialects.mysql import LONGTEXT
from sqlalchemy.orm import DeclarativeBase, mapped_column


class Base(DeclarativeBase):
    pass


class InspectionTask(Base):
    """巡检任务表"""
    __tablename__ = "inspection_tasks"

    id = mapped_column(Integer, primary_key=True)
    task_name = mapped_column(String(150), unique=True, nullable=False)
    machine_name = mapped_column(String(50), nullable=False)
    enabled = mapped_column(Boolean, nullable=False, default=True)


class TaskSchedule(Base):
    """巡检执行计划表"""
    __tablename__ = "task_schedules"
    __table_args__ = (
        UniqueConstraint("task_id", "scheduled_time", name="uq_task_time"),
    )

    id = mapped_column(Integer, primary_key=True)
    task_id = mapped_column(ForeignKey("inspection_tasks.id"), nullable=False)
    scheduled_time = mapped_column(Time, nullable=False)
    timeout_minutes = mapped_column(Integer, nullable=False)


class InspectionRun(Base):
    """巡检执行记录表"""
    __tablename__ = "inspection_runs"
    __table_args__ = (
        UniqueConstraint("schedule_id", "planned_at", name="uq_schedule_planned"),
        Index("ix_runs_planned_at", "planned_at")
    )

    id = mapped_column(Integer, primary_key=True)
    schedule_id = mapped_column(ForeignKey("task_schedules.id"), nullable=False)
    planned_at = mapped_column(DateTime, nullable=False)
    timeout_minutes = mapped_column(Integer, nullable=False)
    status = mapped_column(String(20), nullable=False, default="no_result")
    result_at = mapped_column(DateTime, nullable=True)
    error_message = mapped_column(Text, nullable=True)


class MailRecord(Base):
    """巡检邮件记录表"""
    __tablename__ = "mail_records"

    id = mapped_column(Integer, primary_key=True)
    run_id = mapped_column(ForeignKey("inspection_runs.id"), nullable=True, index=True)
    mail_key = mapped_column(String(64), unique=True, nullable=False)
    message_id = mapped_column(Text, nullable=False)
    sender = mapped_column(String(254), nullable=False)
    subject = mapped_column(String(512), nullable=False)
    task_name = mapped_column(String(150), nullable=False)
    status = mapped_column(String(20), nullable=False)
    mail_time = mapped_column(DateTime, nullable=False)
    error_message = mapped_column(Text, nullable=True)
    body_text = mapped_column(Text().with_variant(LONGTEXT(), "mysql"), nullable=False)
    attachments = mapped_column(JSON, nullable=False)
    raw_path = mapped_column(String(1024), nullable=False)
    match_reason = mapped_column(String(100), nullable=False)
