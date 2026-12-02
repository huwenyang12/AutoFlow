
from alembic import context
from app.db.session import engine
from app.models.inspection import Base

target_metadata = Base.metadata
from app.models.monitor import WorkerStatus, InspectionAlert
from app.models.user import User, UserSession


def run_migrations_online():
    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    raise RuntimeError("当前项目仅配置了在线迁移模式")
else:
    run_migrations_online()
