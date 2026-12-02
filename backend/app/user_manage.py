
import argparse
import re
from getpass import getpass
from sqlalchemy import select, delete
from app.db.session import SessionLocal
from app.models.user import User, UserSession
from app.core.security import hash_password, utc_now

def read_password():
    password = getpass("请输入密码：")
    confirm = getpass("请再次输入密码：")
    if password != confirm:
        raise ValueError("两次密码输入不一致")
    if not 12 <= len(password) <= 128:
        raise ValueError("密码长度必须为12至128个字符")
    return password

def main():
    parser = argparse.ArgumentParser(description="AutoFlow用户管理")
    parser.add_argument("action", choices=[
        "create", "reset-password", "disable", "enable"
    ])
    parser.add_argument("username")
    args = parser.parse_args()

    username = args.username.strip().lower()
    if not re.fullmatch(r"[a-z0-9_.-]{3,64}", username):
        raise ValueError("用户名格式不正确")

    with SessionLocal.begin() as db:
        user = db.scalar(select(User).where(User.username == username))

        if args.action == "create":
            if user:
                raise ValueError("用户已存在")
            db.add(User(
                username=username,
                password_hash=hash_password(read_password()),
                enabled=True,
                created_at=utc_now()
            ))
        else:
            if not user:
                raise ValueError("用户不存在")
            if args.action == "reset-password":
                user.password_hash = hash_password(read_password())
            elif args.action == "disable":
                user.enabled = False
            elif args.action == "enable":
                user.enabled = True

            if args.action in ("reset-password", "disable"):
                db.execute(delete(UserSession).where(
                    UserSession.user_id == user.id
                ))

    print(f"操作成功：{args.action} - {username}")

if __name__ == "__main__":
    main()
