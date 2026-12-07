"""引擎与会话。"""

from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.db.soft_delete import AppSession, install_soft_delete_filter

install_soft_delete_filter()

settings = get_settings()

engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    # 默认 5+10 在「列表封面 ffmpeg + 入库任务」并发时容易耗尽 → members 等接口 500
    pool_size=10,
    max_overflow=20,
    pool_timeout=30,
)

SessionLocal = sessionmaker(
    bind=engine, class_=AppSession, autocommit=False, autoflush=False
)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
