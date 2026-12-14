"""可暂停/手动恢复的任务类型与暂停异常。"""

from __future__ import annotations

from typing import Any

# 支持暂停、租约过期落 paused（不自动续跑）、手动恢复跳过已完成项
PAUSABLE_JOB_TYPES: frozenset[str] = frozenset(
    {
        "assist_batch",
        "model_train",
    }
)


class JobPaused(Exception):
    """Handler 协作暂停：由 PgJobBackend 收尾为 status=paused。"""

    def __init__(self, result: dict[str, Any] | None = None) -> None:
        super().__init__("任务已暂停")
        self.result = result or {}
