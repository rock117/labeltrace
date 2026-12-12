"""Mock 训练：假指标 + 假权重字节。"""

from __future__ import annotations

import hashlib
import time

from app.ml.base import TrainArtifact, TrainContext, TrainProvider, TrainResult


class MockTrainProvider(TrainProvider):
    provider_id = "mock"
    executor_id = "mock"  # 历史别名

    def run(self, ctx: TrainContext) -> TrainResult:
        time.sleep(0.3)
        seed = str(ctx.run_id)
        digest = hashlib.sha256(seed.encode()).hexdigest()[:12]
        fake_pt = (
            b"MOCK_YOLO_WEIGHTS\n"
            + f"run={ctx.run_id}\nversion={ctx.version_id}\n".encode()
            + digest.encode()
        )
        epochs = int(ctx.config.get("epochs") or 3)
        return TrainResult(
            metrics={
                "map50": 0.42 + (int(digest[:2], 16) % 40) / 100.0,
                "map50_95": 0.25,
                "epochs": epochs,
                "provider": "mock",
                "executor": "mock",
            },
            artifacts=[
                TrainArtifact(
                    kind="weights",
                    filename=f"mock_{digest}.pt",
                    body=fake_pt,
                    content_type="application/octet-stream",
                )
            ],
        )


MockTrainExecutor = MockTrainProvider
