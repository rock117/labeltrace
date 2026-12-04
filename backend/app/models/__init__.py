"""ORM 模型。一文件一表；字段与表注释见各模块。"""

from app.db.base import Base
from app.models.annotation import Annotation
from app.models.asset import Asset
from app.models.asset_tag import AssetTag
from app.models.dataset import Dataset
from app.models.dataset_asset import DatasetAsset
from app.models.dataset_class_ref import DatasetClassRef
from app.models.dataset_import import DatasetImport
from app.models.library import Library
from app.models.library_asset import LibraryAsset
from app.models.frame_extract_job import FrameExtractJob
from app.models.ingest_run import IngestRun
from app.models.job import Job
from app.models.membership import Membership
from app.models.project import Project
from app.models.project_class import ProjectClass
from app.models.tag import Tag
from app.models.user import User
from app.models.version import DatasetVersion
from app.models.video_classify_segment import VideoClassifySegment

__all__ = [
    "Base",
    "User",
    "Job",
    "Project",
    "Membership",
    "Library",
    "LibraryAsset",
    "Asset",
    "FrameExtractJob",
    "Tag",
    "AssetTag",
    "Dataset",
    "DatasetClassRef",
    "ProjectClass",
    "DatasetAsset",
    "DatasetImport",
    "IngestRun",
    "Annotation",
    "DatasetVersion",
    "VideoClassifySegment",
]
