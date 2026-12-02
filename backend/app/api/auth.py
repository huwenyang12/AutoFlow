
from datetime import timedelta
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select, delete
from app.api.deps import DBSession
from app.core.security import (
    COOKIE_NAME, CurrentUser, DUMMY_HASH,
    cookie_secure, session_hours, utc_now,
    create_token, token_digest, get_cookie_token,
    verify_password, require_csrf_header, login_limiter
)
from app.models.user import User, UserSession
from app.schemas.auth import LoginRequest, UserResponse, LogoutResponse

router = APIRouter(prefix="/auth", tags=["用户认证"])

@router.post(
    "/login",
    response_model=UserResponse,
    dependencies=[Depends(require_csrf_header)],
    summary="用户登录"
)
def login(data: LoginRequest, request: Request, response: Response, db: DBSession):
    client_ip = request.client.host if request.client else "unknown"
    login_limiter.check(client_ip)

    username = data.username.strip().lower()
    user = db.scalar(select(User).where(User.username == username))
    password_hash = user.password_hash if user else DUMMY_HASH
    valid = verify_password(data.password, password_hash)

    if not user or not valid or not user.enabled:
        raise HTTPException(status_code=401, detail="用户名或密码错误")

    now = utc_now()
    hours = session_hours()
    token = create_token()

    db.execute(delete(UserSession).where(UserSession.expires_at <= now))

    old_token = get_cookie_token(request)
    if old_token:
        db.execute(delete(UserSession).where(
            UserSession.token_hash == token_digest(old_token)
        ))

    db.add(UserSession(
        token_hash=token_digest(token),
        user_id=user.id,
        created_at=now,
        expires_at=now + timedelta(hours=hours)
    ))
    db.commit()

    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        max_age=hours * 3600,
        httponly=True,
        secure=cookie_secure(),
        samesite="strict",
        path="/api"
    )
    return user

@router.get("/me", response_model=UserResponse, summary="获取当前登录用户")
def current_user(user: CurrentUser):
    return user

@router.post(
    "/logout",
    response_model=LogoutResponse,
    dependencies=[Depends(require_csrf_header)],
    summary="退出登录"
)
def logout(request: Request, response: Response, db: DBSession):
    token = get_cookie_token(request)
    if token:
        db.execute(delete(UserSession).where(
            UserSession.token_hash == token_digest(token)
        ))
        db.commit()

    response.delete_cookie(
        key=COOKIE_NAME,
        path="/api",
        secure=cookie_secure(),
        httponly=True,
        samesite="strict"
    )
    return {"message": "已退出登录"}
