import hashlib
import re
from pathlib import Path
from app.services.storage_service import ensure_disk_space

class ReportStorageError(RuntimeError):
    """报告存储异常"""

class ReportNotFoundError(ReportStorageError):
    """报告不存在或路径无效"""

class ReportIntegrityError(ReportStorageError):
    """报告完整性校验失败"""

class LocalReportStorage:
    """本地PDF报告存储实现"""
    def __init__(self, report_dir):
        self.report_dir = Path(report_dir).resolve()

    @staticmethod
    def sha256(path):
        with Path(path).open("rb") as f:
            return hashlib.file_digest(f, "sha256").hexdigest()

    def save_pdf(self, mail_key, data):
        """保存PDF，使用内容哈希作为文件名称"""
        if not re.fullmatch(r"[a-f0-9]{64}", mail_key):
            raise ValueError("无效的邮件标识")
        if not data or not data.startswith(b"%PDF-"):
            raise ValueError("无效的PDF文件")
        digest = hashlib.sha256(data).hexdigest()
        folder = self.report_dir / mail_key
        path = folder / f"{digest}.pdf"
        if folder.resolve() != folder or path.is_symlink():
            raise ReportStorageError("报告存储路径无效")
        if path.is_file() and self.sha256(path) == digest:
            return path
        ensure_disk_space(self.report_dir, len(data))
        folder.mkdir(parents=True, exist_ok=True)
        temp_path = path.with_suffix(".pdf.tmp")
        try:
            with temp_path.open("xb") as f:
                f.write(data)
            temp_path.replace(path)
        except FileExistsError:
            raise ReportStorageError("存在未完成的报告临时文件")
        except Exception:
            temp_path.unlink(missing_ok=True)
            raise
        return path

    def resolve_pdf(self, attachment, root_dir):
        """验证数据库中的附件路径并返回本地文件"""
        if not isinstance(attachment, dict):
            raise ReportNotFoundError("报告记录无效")
        stored_path = attachment.get("path")
        if not isinstance(stored_path, str) or not stored_path:
            raise ReportNotFoundError("报告文件不存在")
        relative = Path(stored_path)
        if relative.is_absolute() or ".." in relative.parts:
            raise ReportNotFoundError("报告路径无效")
        try:
            path = (Path(root_dir) / relative).resolve(strict=True)
            if not path.is_relative_to(self.report_dir):
                raise ReportNotFoundError("报告路径无效")
            if not path.is_file() or path.suffix.lower() != ".pdf":
                raise ReportNotFoundError("报告文件不存在")
            if path.stat().st_size != attachment.get("size"):
                raise ReportIntegrityError("报告文件大小异常")
            with path.open("rb") as f:
                if f.read(5) != b"%PDF-":
                    raise ReportIntegrityError("报告文件格式异常")
            if re.fullmatch(r"[a-f0-9]{64}", path.stem):
                if self.sha256(path) != path.stem:
                    raise ReportIntegrityError("报告文件哈希异常")
        except OSError as exc:
            raise ReportNotFoundError("报告文件无法读取") from exc
        return path
    
def get_report_storage(report_dir):
    """根据配置选择报告存储后端"""
    import os
    backend = os.getenv(
        "REPORT_STORAGE_BACKEND", "local"
    ).strip().lower()
    if backend == "local":
        return LocalReportStorage(report_dir)
    if backend == "cos":
        from app.services.cos_storage import CosReportStorage
        return CosReportStorage.from_env()
    raise ValueError(f"不支持的存储后端：{backend}")