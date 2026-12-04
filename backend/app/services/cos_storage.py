import os
import re
import hashlib
from qcloud_cos import CosConfig, CosS3Client
from qcloud_cos.cos_exception import CosServiceError, CosClientError
from app.services.report_storage import (
    ReportStorageError,
    ReportNotFoundError,
    ReportIntegrityError
)

MAX_PDF_BYTES = 32 * 1024 * 1024

class CosReportStorage:
    """腾讯云COS报告存储实现"""
    def __init__(self, client, bucket):
        self.client = client
        self.bucket = bucket

    @classmethod
    def from_env(cls):
        """从环境变量初始化COS客户端"""
        region = os.getenv("COS_REGION", "").strip()
        bucket = os.getenv("COS_BUCKET", "").strip()
        secret_id = os.getenv("COS_SECRET_ID", "").strip()
        secret_key = os.getenv("COS_SECRET_KEY", "").strip()
        if not all([region, bucket, secret_id, secret_key]):
            raise ValueError("COS配置不完整")
        config = CosConfig(
            Region=region,
            SecretId=secret_id,
            SecretKey=secret_key,
            Scheme="https"
        )
        return cls(CosS3Client(config), bucket)

    def save_pdf(self, mail_key, data):
        """上传PDF并验证远程对象内容"""
        if not re.fullmatch(r"[a-f0-9]{64}", mail_key):
            raise ValueError("无效的邮件标识")
        if not data or not data.startswith(b"%PDF-"):
            raise ValueError("无效的PDF文件")
        if len(data) > MAX_PDF_BYTES:
            raise ValueError("PDF超过允许的大小限制")
        digest = hashlib.sha256(data).hexdigest()
        key = f"reports/{mail_key}/{digest}.pdf"
        attachment = {
            "storage": "cos",
            "key": key,
            "sha256": digest,
            "size": len(data)
        }
        try:
            self.read_pdf(attachment)
            return attachment
        except ReportNotFoundError:
            pass
        try:
            self.client.put_object(
                Bucket=self.bucket,
                Key=key,
                Body=data,
                ContentType="application/pdf",
                EnableMD5=True
            )
        except (CosServiceError, CosClientError) as exc:
            raise ReportStorageError("COS报告上传失败") from exc
        self.read_pdf(attachment)
        return attachment

    def read_pdf(self, attachment):
        """读取COS报告并验证大小、格式和哈希"""
        key = attachment.get("key", "")
        digest = attachment.get("sha256", "")
        size = attachment.get("size")
        if (
            attachment.get("storage") != "cos"
            or not isinstance(key, str)
            or not re.fullmatch(
                r"reports/[a-f0-9]{64}/[a-f0-9]{64}\.pdf", key
            )
            or not isinstance(digest, str)
            or key.rsplit("/", 1)[-1] != f"{digest}.pdf"
        ):
            raise ReportNotFoundError("COS报告路径无效")
        if type(size) is not int or not 5 <= size <= MAX_PDF_BYTES:
            raise ReportIntegrityError("报告大小无效")
        try:
            response = self.client.get_object(
                Bucket=self.bucket,
                Key=key
            )
            stream = response["Body"].get_raw_stream()
            try:
                buffer = bytearray()
                while True:
                    chunk = stream.read(64 * 1024)
                    if not chunk:
                        break
                    buffer.extend(chunk)
                    if len(buffer) > size:
                        raise ReportIntegrityError("报告大小异常")
                data = bytes(buffer)
            finally:
                stream.close()
        except CosServiceError as exc:
            if (
                exc.get_status_code() == 404
                and exc.get_error_code() == "NoSuchKey"
            ):
                raise ReportNotFoundError("COS报告不存在") from exc
            raise ReportStorageError("COS报告读取失败") from exc
        except CosClientError as exc:
            raise ReportStorageError("COS连接失败") from exc
        if len(data) != size:
            raise ReportIntegrityError("报告大小异常")
        if not data.startswith(b"%PDF-"):
            raise ReportIntegrityError("报告格式异常")
        if hashlib.sha256(data).hexdigest() != digest:
            raise ReportIntegrityError("报告哈希异常")
        return data