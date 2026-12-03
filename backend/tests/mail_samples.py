from email.message import EmailMessage
from pathlib import Path

def write_mail_samples(folder):
    """生成独立的模拟巡检邮件"""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    success = EmailMessage()
    success["From"] = "test@example.invalid"
    success["To"] = "receiver@example.invalid"
    success["Subject"] = "权益平台（政务外网）-网络安全巡检报告2026-12-01"
    success["Date"] = "Tue, 01 Dec 2026 01:17:07 -0000"
    success["Message-ID"] = "<success-test@example.invalid>"
    success.set_content("容器安全：正常，仅用于自动化测试")
    success.add_attachment(
        b"%PDF-1.4\n%%EOF\n",
        maintype="application",
        subtype="pdf",
        filename="test_report.pdf"
    )
    (folder / "success_2026-12-01.eml").write_bytes(success.as_bytes())
    failed = EmailMessage()
    failed["From"] = "test@example.invalid"
    failed["To"] = "receiver@example.invalid"
    failed["Subject"] = "网管中心-网络安全运行失败通知"
    failed["Date"] = "Mon, 30 Nov 2026 08:35:36 +0800"
    failed["Message-ID"] = "<failed-test@example.invalid>"
    failed.set_content("异常信息：查找控件超时！执行动作_全选")
    (folder / "failed_2026-11-30.eml").write_bytes(failed.as_bytes())
    return folder