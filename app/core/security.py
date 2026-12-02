
import hashlib
import os
import re
import secrets
from collections import OrderedDict, deque
from datetime import datetime, timezone
from threading import Lock
from time import monotonic
from typing import Annotated
from fastapi import Depends, HTTPException, Request
from pwdlib import PasswordHash
from sqlalchemy import select
from app.api.deps import DBSession
from app.models.user import User, UserSession

COOKIE_NAME = "autoflow_session"
password_hasher = PasswordHash.recommended()
DUMMY_HASH = password_hasher.hash(secrets.token_urlsafe(32))

def utc_now():
    return datetime.now(timezone.utc).replace(tzinfo=None)

def hash_password(password):
    return password_hasher.hash(password)

def verify_password(password, password_hash):
    return password_hasher.verify(password, password_hash)

def create_token():
    return secrets.token_urlsafe(32)

def token_digest(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()

def get_cookie_token(request):
    token = request.cookies.get(COOKIE_NAME, "")
    return token if re.fullmatch(r"[A-Za-z0-9_-]{43}", token) else None

def cookie_secure():
    return os.getenv("COOKIE_SECURE", "true").lower() != "false"

def session_hours():
    value = int(os.getenv("SESSION_HOURS", "8"))
    if not 1 <= value <= 24:
        raise ValueError("SESSION_HOURS必须在1至24之间")
    return value

def require_csrf_header(request: Request):
    if request.headers.get("X-AutoFlow-CSRF") != "1":
        raise HTTPException(status_code=403, detail="请求安全校验失败")

def require_user(request: Request, db: DBSession):
    """验证当前登录会话"""
    token = get_cookie_token(request)
    user = None
    if token:
        user = db.scalar(
            select(User)
            .join(UserSession, UserSession.user_id == User.id)
            .where(
                UserSession.token_hash == token_digest(token),
                UserSession.expires_at > utc_now(),
                User.enabled.is_(True)
            )
        )
    if user is None:
        raise HTTPException(
            status_code=401,
            detail="未登录或登录已过期"
        )
    return user

CurrentUser = Annotated[User, Depends(require_user)]

class LoginLimiter:
    """单进程登录请求限流"""
    def __init__(self, limit=10, window=60):
        self.limit = limit
        self.window = window
        self.buckets = OrderedDict()
        self.lock = Lock()

    def check(self, key):
        now = monotonic()
        with self.lock:
            queue = self.buckets.setdefault(key, deque())
            self.buckets.move_to_end(key)
            while queue and now - queue[0] >= self.window:
                queue.popleft()
            if len(queue) >= self.limit:
                raise HTTPException(
                    status_code=429,
                    detail="登录尝试过于频繁，请稍后重试",
                    headers={"Retry-After": str(self.window)}
                )
            queue.append(now)
            while len(self.buckets) > 2048:
                self.buckets.popitem(last=False)

login_limiter = LoginLimiter()
