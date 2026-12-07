"""启动时按 PLATFORM_ADMINS 提升已注册用户，不自动降权。"""

from __future__ import annotations

from sqlalchemy import select

from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.session import SessionLocal
from app.db.soft_delete import INCLUDE_DELETED
from app.models.user import User

logger = get_logger("labeltrace.auth.platform_admins")


def promote_platform_admins() -> None:
    raw = get_settings().platform_admins or ""
    names = [part.strip() for part in raw.replace(";", ",").split(",") if part.strip()]
    if not names:
        return
    db = SessionLocal()
    try:
        rows = list(
            db.scalars(
                select(User)
                .where(User.username.in_(names))
                .execution_options(**INCLUDE_DELETED)
            ).all()
        )
        changed = False
        for user in rows:
            if not user.is_platform_admin:
                user.is_platform_admin = True
                changed = True
                logger.info(
                    "platform_admin_promoted user_id=%s username=%s",
                    user.id,
                    user.username,
                )
        if changed:
            db.commit()
    finally:
        db.close()
