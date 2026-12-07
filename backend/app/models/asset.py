"""素材 Asset：image / video / frame。"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, SoftDeleteMixin

_TABLE = (
    "素材：image / video / frame，二进制按 content_hash 落 BlobStore。"
    "主键：id。"
    "索引：project_id、media_kind、parent_video_id、extract_job_id、"
    "classify_segment_id、library_id、import_id、created_by；"
    "部分唯一索引 uq_asset_project_hash_media(project_id, content_hash) "
    "WHERE media_kind IN ('image','video') AND is_deleted = 0；"
    "部分唯一索引 uq_frame_extract_frame_index(extract_job_id, frame_index) "
    "WHERE media_kind = 'frame' AND extract_job_id IS NOT NULL AND is_deleted = 0。"
    "关系：project_id → projects.id ON DELETE RESTRICT；"
    "parent_video_id → assets.id ON DELETE RESTRICT；"
    "library_id → libraries.id ON DELETE SET NULL（主展示库，可空；"
    "多库挂载以 library_assets 为准）；"
    "created_by 逻辑对应用户 id（字符串），无数据库外键，可空（历史行）；"
    "extract_job_id 逻辑对应 frame_extract_jobs.id，无外键；"
    "classify_segment_id 逻辑对应 video_classify_segments.id，无外键；"
    "import_id 逻辑对应 dataset_imports.id，无外键；"
    "被 dataset_assets.asset_id（RESTRICT）、annotations.asset_id（RESTRICT）、"
    "asset_tags.asset_id（RESTRICT）、frame_extract_jobs.asset_id（RESTRICT）、"
    "video_classify_segments.asset_id（RESTRICT）引用。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)


class Asset(SoftDeleteMixin, Base):
    __tablename__ = "assets"
    __table_args__ = (
        # image/video 内容去重；frame 允许同图不同帧号，按任务+帧号唯一
        Index(
            "uq_asset_project_hash_media",
            "project_id",
            "content_hash",
            unique=True,
            postgresql_where=text(
                "media_kind IN ('image', 'video') AND is_deleted = 0"
            ),
        ),
        Index(
            "uq_frame_extract_frame_index",
            "extract_job_id",
            "frame_index",
            unique=True,
            postgresql_where=text(
                "media_kind = 'frame' AND extract_job_id IS NOT NULL AND is_deleted = 0"
            ),
        ),
        {"comment": _TABLE},
    )
    __doc__ = _TABLE

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        comment="主键",
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="外键 → projects.id，ON DELETE RESTRICT；索引；内容去重唯一索引的一部分",
    )
    media_kind: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        index=True,
        comment="image | video | frame；索引；决定两条部分唯一索引是否生效",
    )
    parent_video_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("assets.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="外键 → assets.id（源视频），ON DELETE RESTRICT；frame 使用；索引",
    )
    frame_index: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        comment="帧序号；frame 使用；与 extract_job_id 组成部分唯一索引",
    )
    extract_job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        index=True,
        comment="逻辑对应 frame_extract_jobs.id，无外键；索引；部分唯一索引的一部分",
    )
    classify_segment_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        index=True,
        comment="逻辑对应 video_classify_segments.id，无外键；"
        "视频分类采样产出的 frame 使用；索引",
    )
    duration_ms: Mapped[int | None] = mapped_column(
        Integer, nullable=True, comment="视频时长（毫秒），video 使用"
    )
    fps: Mapped[float | None] = mapped_column(
        Float, nullable=True, comment="视频帧率，video 使用"
    )
    frame_count: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        comment="视频总帧数；优先容器 nb_frames，否则按时长×帧率估算写入；"
        "历史行可空。列表展示用，禁止运行时解码数帧",
    )
    size_bytes: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        comment="对象字节数（上传 len 或入库文件 size）；历史行可空",
    )
    library_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("libraries.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="外键 → libraries.id，ON DELETE SET NULL；库可见素材所在素材库；索引",
    )
    library_visible: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        comment="是否出现在素材库浏览列表；抽帧与导入图默认 false",
    )
    origin: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        comment="upload | import | extract | ingest",
    )
    import_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        index=True,
        comment="逻辑对应 dataset_imports.id，无外键；索引",
    )
    content_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        comment="内容哈希；image/video 在项目内部分唯一",
    )
    storage_backend: Mapped[str] = mapped_column(
        String(32), nullable=False, comment="BlobStore 后端 id"
    )
    storage_key: Mapped[str] = mapped_column(
        String(512), nullable=False, comment="BlobStore 对象键"
    )
    filename: Mapped[str] = mapped_column(
        String(512), nullable=False, comment="原始文件名，用于下载展示"
    )
    source_path: Mapped[str | None] = mapped_column(
        String(2048),
        nullable=True,
        comment="相对路径：入库根下或导入包内；可空。不当 Blob 定位键",
    )
    source_abspath: Mapped[str | None] = mapped_column(
        String(4096),
        nullable=True,
        comment="服务端硬链接入库时的源文件绝对路径；仅 origin=ingest 写入，可空。无索引、无外键",
    )
    source_root: Mapped[str | None] = mapped_column(
        String(2048),
        nullable=True,
        comment="服务端入库时的源根目录（当次 media_root/yolo_root）；"
        "仅 origin=ingest 显式写入，可空（历史行）。展示源目录只信本字段，禁止路径猜测",
    )
    width: Mapped[int | None] = mapped_column(
        Integer, nullable=True, comment="像素宽，可空"
    )
    height: Mapped[int | None] = mapped_column(
        Integer, nullable=True, comment="像素高，可空"
    )
    mime: Mapped[str | None] = mapped_column(
        String(128), nullable=True, comment="MIME 类型，可空"
    )
    created_by: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        index=True,
        comment="上传/创建者 users.id 字符串；可空（历史行）；无数据库外键；索引",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        comment="入库时间",
    )
