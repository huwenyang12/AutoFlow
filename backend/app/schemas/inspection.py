
from datetime import date, datetime, time
from typing import Generic, Literal, TypeVar
from pydantic import BaseModel, ConfigDict

RunStatus = Literal["pending", "waiting", "success", "failed", "timeout"]
T = TypeVar("T")

class PageResult(BaseModel, Generic[T]):
    total: int
    page: int
    page_size: int
    total_pages: int
    items: list[T]

class OverviewResponse(BaseModel):
    date: date
    total_tasks: int
    total: int
    success: int
    failed: int
    timeout: int
    pending: int
    waiting: int
    success_rate: float | None
    completion_rate: float | None

class ScheduleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    scheduled_time: time
    timeout_minutes: int

class TaskResponse(BaseModel):
    id: int
    task_name: str
    machine_name: str
    enabled: bool
    schedules: list[ScheduleResponse]

class RunResponse(BaseModel):
    id: int
    task_id: int
    schedule_id: int
    task_name: str
    machine_name: str
    planned_at: datetime
    result_at: datetime | None
    timeout_minutes: int
    status: RunStatus
    error_message: str | None

class MatrixItem(BaseModel):
    task_id: int
    task_name: str
    machine_name: str
    runs: list[RunResponse]

class MatrixResponse(BaseModel):
    date: date
    items: list[MatrixItem]

class MailResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    run_id: int | None
    subject: str
    task_name: str
    sender: str
    status: Literal["success", "failed"]
    mail_time: datetime
    error_message: str | None
    match_reason: str

class AttachmentResponse(BaseModel):
    filename: str
    size: int

class MailDetailResponse(MailResponse):
    body_text: str
    attachments: list[AttachmentResponse]

class RunDetailResponse(RunResponse):
    mails: list[MailResponse]

class HealthResponse(BaseModel):
    project: str
    version: str
    status: str
    database: str
    time: datetime

class WorkerResponse(BaseModel):
    status: str
    stale: bool
    last_started_at: datetime | None = None
    last_finished_at: datetime | None = None
    last_sync_at: datetime | None = None
    last_error: str | None = None

class AlertResponse(BaseModel):
    id: int
    run_id: int
    task_name: str
    planned_at: datetime
    kind: Literal["failed", "timeout"]
    detected_at: datetime
    last_opened_at: datetime
    resolved_at: datetime | None
