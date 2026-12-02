
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import mapped_column
from app.models.inspection import Base

class User(Base):
    """用户表"""
    __tablename__ = "users"

    id = mapped_column(Integer, primary_key=True)
    username = mapped_column(String(64), unique=True, nullable=False)
    password_hash = mapped_column(String(255), nullable=False)
    enabled = mapped_column(Boolean, nullable=False, default=True)
    created_at = mapped_column(DateTime, nullable=False)

class UserSession(Base):
    """用户登录会话表"""
    __tablename__ = "user_sessions"

    token_hash = mapped_column(String(64), primary_key=True)
    user_id = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    created_at = mapped_column(DateTime, nullable=False)
    expires_at = mapped_column(DateTime, nullable=False, index=True)
