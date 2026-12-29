"""共用项目词表；只通过目标类型自己的关联表读写挂载。"""

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.errors import ValidationAppError
from app.db.soft_delete import INCLUDE_DELETED, mark_deleted, restore_deleted
from app.models.asset import Asset
from app.models.asset_tag import AssetTag
from app.models.dataset import Dataset
from app.models.dataset_tag import DatasetTag
from app.models.ml_model import MlModel
from app.models.ml_model_tag import MlModelTag
from app.models.tag import Tag


def project_tags(
    db: Session, project_id: UUID, tag_ids: list[UUID], *, lock: bool = False
) -> list[Tag]:
    ids = set(tag_ids)
    if not ids:
        return []
    stmt = select(Tag).where(Tag.project_id == project_id, Tag.id.in_(ids)).order_by(Tag.name)
    if lock:
        # 写挂载时阻止词表被并发删除；不同对象可同时挂同一标签。
        stmt = stmt.with_for_update(read=True)
    tags = list(db.scalars(stmt))
    if len(tags) != len(ids):
        raise ValidationAppError("含非法、已删除或不属于本项目的标签")
    return tags


def replace_tags(
    db: Session, target: Asset | Dataset | MlModel, tag_ids: list[UUID], user_id: str
) -> list[Tag]:
    """调用方已锁定目标行，同一对象的覆盖写入串行执行。"""
    tags = project_tags(db, target.project_id, tag_ids, lock=True)
    if isinstance(target, Dataset):
        model, key = DatasetTag, DatasetTag.dataset_id
    elif isinstance(target, MlModel):
        model, key = MlModelTag, MlModelTag.model_id
    else:
        model, key = AssetTag, AssetTag.asset_id
    existing = db.scalars(
        select(model).where(key == target.id).execution_options(**INCLUDE_DELETED)
    )
    by_tag = {row.tag_id: row for row in existing}
    wanted = set(tag_ids)
    for tid, row in by_tag.items():
        if tid not in wanted:
            mark_deleted(row, user_id)
    for tid in wanted:
        if tid not in by_tag:
            db.add(model(**{key.key: target.id}, tag_id=tid))
        elif by_tag[tid].is_deleted:
            restore_deleted(by_tag[tid])
    return tags


def delete_project_tag(db: Session, tag: Tag, user_id: str) -> None:
    # 不按可见用量过滤：隐藏素材和已删数据集的挂载也必须解绑。
    deleted_at = datetime.now(timezone.utc)
    for model in (AssetTag, DatasetTag, MlModelTag):
        db.execute(
            update(model)
            .where(model.tag_id == tag.id, model.is_deleted == 0)
            .values(is_deleted=1, deleted_at=deleted_at, deleted_by=user_id)
        )
    mark_deleted(tag, user_id)
