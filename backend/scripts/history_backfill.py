import os
import re
import ssl
import argparse
import hashlib
import imaplib
import shutil
import tempfile
from datetime import date, timezone, timedelta
from collections import Counter
from email import policy
from email.parser import BytesParser
from email.utils import parseaddr, parsedate_to_datetime
from app.collectors.mail_collector import get_mail_folders, quote
from app.collectors.mail_parser import EMAIL_DIR, CN_TZ, parse_subject

STAGING_DIR = EMAIL_DIR / "history-staging"
GIB = 1024 ** 3
MIB = 1024 ** 2
MAX_MESSAGE_BYTES = 64 * MIB

def check_disk(required=0):
    """检查磁盘剩余空间及预计使用率"""
    usage = shutil.disk_usage(EMAIL_DIR)
    projected = (usage.used + required) / (usage.used + usage.free) * 100
    if usage.free - required < 6 * GIB or projected >= 85:
        raise RuntimeError("磁盘容量不足，停止历史邮件采集")

def parse_header(raw):
    """解析邮件头并转换为北京时间"""
    msg = BytesParser(policy=policy.default).parsebytes(
        raw, headersonly=True
    )
    sender = parseaddr(str(msg.get("From", "")))[1]
    raw_date = next(
        (v for k, v in msg.raw_items() if k.lower() == "date"), ""
    )
    dt = parsedate_to_datetime(raw_date)
    if dt.tzinfo is None:
        if re.search(r"\s-0000(?:\s*\([^)]*\))*\s*$", raw_date):
            dt = dt.replace(tzinfo=timezone.utc)
        else:
            raise ValueError("邮件时间缺少时区")
    task, status = parse_subject(str(msg.get("Subject", "")).strip())
    return sender.lower(), dt.astimezone(CN_TZ).date(), task, status

def select_folder(client, folder):
    """以只读方式打开文件夹并获取UIDVALIDITY"""
    status, _ = client.select(quote(folder), readonly=True)
    if status != "OK":
        raise RuntimeError("打开邮件文件夹失败")
    _, values = client.response("UIDVALIDITY")
    value = values[0] if values else None
    if not value or not value.isdigit():
        raise RuntimeError("无法获取UIDVALIDITY")
    return value.decode()

def discover(client, config, start, end):
    """获取历史邮件候选清单，不下载正文"""
    candidates = []
    for index, folder in enumerate(get_mail_folders(), 1):
        validity = select_folder(client, folder)
        scope = (
            f"{config['host']}:{config['port']}|"
            f"{config['user']}|{folder}|{validity}"
        )
        scope_key = hashlib.sha256(scope.encode()).hexdigest()[:24]
        status, response = client.uid(
            "search", None, "SINCE", "01-Oct-2026",
            "FROM", quote(config["sender"])
        )
        if status != "OK":
            raise RuntimeError("搜索历史邮件失败")
        uids = (response[0] or b"").split()
        print(f"文件夹{index}：候选邮件{len(uids)}封", flush=True)
        for offset in range(0, len(uids), 50):
            batch = uids[offset:offset + 50]
            status, response = client.uid(
                "fetch", b",".join(batch),
                "(UID RFC822.SIZE BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])"
            )
            if status != "OK":
                raise RuntimeError("获取邮件头失败")
            seen = set()
            for item in response:
                if not isinstance(item, tuple):
                    continue
                meta, raw = item
                uid_match = re.search(rb"\bUID (\d+)", meta)
                size_match = re.search(rb"\bRFC822\.SIZE (\d+)", meta)
                if not uid_match or not size_match:
                    continue
                uid = uid_match.group(1)
                if uid not in batch or uid in seen:
                    continue
                seen.add(uid)
                sender, day, task, result = parse_header(raw)
                if sender != config["sender"].lower():
                    continue
                if not start <= day <= end:
                    continue
                candidates.append({
                    "folder": folder,
                    "validity": validity,
                    "uid": uid,
                    "day": day,
                    "size": int(size_match.group(1)),
                    "header": (sender, day, task, result),
                    "filename": f"imap_{scope_key}_{uid.decode()}.eml"
                })
            if set(batch) != seen:
                raise RuntimeError("部分邮件头获取不完整")
    return sorted(
        candidates,
        key=lambda x: (x["day"], x["folder"], int(x["uid"]))
    )

def validate_existing(path, item):
    """验证已下载文件，支持中断后继续执行"""
    if path.is_symlink() or not path.is_file():
        raise RuntimeError("暂存文件类型异常")
    if path.stat().st_size != item["size"]:
        raise RuntimeError(f"已有文件大小异常：{path.name}")
    if parse_header(path.read_bytes()) != item["header"]:
        raise RuntimeError(f"已有文件邮件头异常：{path.name}")

def download(client, item, path):
    """下载单封邮件，校验后原子写入"""
    size = item["size"]
    if not 0 < size <= MAX_MESSAGE_BYTES:
        raise RuntimeError("邮件大小超过允许范围")
    check_disk(size + 16 * MIB)
    status, response = client.uid(
        "fetch", item["uid"], "(BODY.PEEK[])"
    )
    if status != "OK":
        raise RuntimeError("获取邮件正文失败")
    raw = next(
        (x[1] for x in response if isinstance(x, tuple)
         and isinstance(x[1], bytes)), None
    )
    if raw is None or len(raw) != size:
        raise RuntimeError("邮件正文长度校验失败")
    if parse_header(raw) != item["header"]:
        raise RuntimeError("邮件头与预检结果不一致")
    check_disk(len(raw))
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=path.parent, suffix=".tmp", delete=False
        ) as f:
            temp_path = f.name
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp_path, path)
    finally:
        if temp_path and os.path.exists(temp_path):
            os.unlink(temp_path)

def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description="AutoFlow历史邮件采集")
    parser.add_argument("--start", required=True, type=date.fromisoformat)
    parser.add_argument("--end", required=True, type=date.fromisoformat)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.start > args.end:
        parser.error("开始日期不能晚于结束日期")
    config = {
        "host": os.environ["IMAP_HOST"],
        "port": int(os.getenv("IMAP_PORT", "993")),
        "user": os.environ["IMAP_USER"],
        "password": os.environ["IMAP_PASSWORD"],
        "sender": os.environ["MAIL_SENDER"]
    }
    counts = Counter()
    with imaplib.IMAP4_SSL(
        config["host"], config["port"],
        ssl_context=ssl.create_default_context(),
        timeout=60
    ) as client:
        client.login(config["user"], config["password"])
        items = discover(client, config, args.start, args.end)
        daily = Counter(x["day"] for x in items)
        print("========== 历史邮件预检 ==========")
        day = args.start
        while day <= args.end:
            print(f"{day}：{daily[day]}封")
            day += timedelta(days=1)
        if not items:
            raise RuntimeError("指定日期范围没有可采集邮件")
        pending = []
        for item in items:
            path = STAGING_DIR / str(item["day"]) / item["filename"]
            if path.exists() or path.is_symlink():
                validate_existing(path, item)
                counts["skipped"] += 1
            else:
                pending.append((item, path))
        required = sum(x["size"] for x, _ in pending)
        print("候选邮件：", len(items))
        print("已暂存：", counts["skipped"])
        print("待下载：", len(pending))
        print(f"预计下载容量：{required / MIB:.2f} MiB")
        check_disk(required + 128 * MIB)
        if args.dry_run:
            print("预检完成，未下载任何邮件")
            return
        selected = None
        for item, path in pending:
            if selected != item["folder"]:
                validity = select_folder(client, item["folder"])
                if validity != item["validity"]:
                    raise RuntimeError("UIDVALIDITY发生变化，请重新预检")
                selected = item["folder"]
            download(client, item, path)
            counts["downloaded"] += 1
            counts["bytes"] += item["size"]
            if counts["downloaded"] % 10 == 0:
                print(
                    f"下载进度：{counts['downloaded']}/{len(pending)}，"
                    f"{counts['bytes'] / MIB:.2f} MiB",
                    flush=True
                )
    print("========== 历史邮件采集完成 ==========")
    print("下载成功：", counts["downloaded"])
    print("重复跳过：", counts["skipped"])
    print(f"新增容量：{counts['bytes'] / MIB:.2f} MiB")
    print("暂存目录：", STAGING_DIR)

if __name__ == "__main__":
    main()
