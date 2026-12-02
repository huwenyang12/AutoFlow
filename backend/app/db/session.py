
import os
import ssl
from pathlib import Path
from dotenv import load_dotenv
from sqlalchemy import create_engine, URL, text
from sqlalchemy.orm import sessionmaker

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

DATABASE_URL = URL.create(
    drivername="mysql+pymysql",
    username=os.environ["DB_USER"],
    password=os.environ["DB_PASSWORD"],
    host=os.environ["DB_HOST"],
    port=int(os.getenv("DB_PORT", "3306")),
    database=os.getenv("DB_NAME", "autoflow"),
    query={"charset": "utf8mb4"}
)

connect_args = {
    "connect_timeout": 10,
    "read_timeout": 30,
    "write_timeout": 30
}
if os.getenv("DB_SSL_CA"):
    connect_args["ssl"] = ssl.create_default_context(
        cafile=os.environ["DB_SSL_CA"]
    )

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    pool_recycle=1800,
    echo=False,
    connect_args=connect_args
)

SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def get_db():
    with SessionLocal() as db:
        yield db


if __name__ == "__main__":
    with engine.connect() as connection:
        version = connection.execute(text("SELECT VERSION()")).scalar()
        print(f"MySQL数据库连接成功，版本：{version}")
