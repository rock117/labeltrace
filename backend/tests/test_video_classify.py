"""视频分类时间段：重叠校验、classification 启用、采样并加入数据集。"""

from __future__ import annotations

import time
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app
from app.media.ffmpeg import extract_frames_stride_range_ms, make_sample_video


def _h(user: str) -> dict[str, str]:
    return {"X-User-Id": user}


def test_extract_frames_stride_range_ms(tmp_path: Path) -> None:
    video = make_sample_video(tmp_path / "clip.mp4", seconds=2.0, fps=10)
    out = tmp_path / "frames"
    frames = extract_frames_stride_range_ms(
        video,
        start_ms=200,
        end_ms=1200,
        stride=2,
        out_dir=out,
    )
    assert len(frames) >= 1
    assert frames[0].path.suffix.lower() == ".jpg"
    assert frames[0].time_ms >= 200


def test_video_classify_segment_overlap_and_sample(tmp_path: Path) -> None:
    video_path = make_sample_video(tmp_path / "clip.mp4", seconds=2.0, fps=10)
    raw = video_path.read_bytes()

    with TestClient(app) as client:
        pid = client.post(
            "/api/v1/projects", json={"name": "视频分类"}, headers=_h("vc")
        ).json()["id"]
        lib = client.post(
            f"/api/v1/projects/{pid}/libraries",
            json={"name": "拍"},
            headers=_h("vc"),
        ).json()["id"]
        video = client.post(
            f"/api/v1/libraries/{lib}/assets",
            headers=_h("vc"),
            files={"file": ("c.mp4", raw, "video/mp4")},
        ).json()
        vid = video["id"]

        cls = client.post(
            f"/api/v1/projects/{pid}/classes",
            json={"name": "安全帽"},
            headers=_h("vc"),
        ).json()
        cid = cls["id"]

        ds = client.post(
            f"/api/v1/projects/{pid}/datasets",
            json={"name": "分类集", "enabledAnnotationTypes": ["classification"]},
            headers=_h("vc"),
        ).json()
        did = ds["id"]
        client.put(
            f"/api/v1/datasets/{did}/classes",
            json={"classIds": [cid]},
            headers=_h("vc"),
        )
        # 确保启用 classification（创建参数若被忽略则补丁）
        if "classification" not in (ds.get("enabled_annotation_types") or []):
            client.put(
                f"/api/v1/datasets/{did}/annotation-types",
                json={"enabledAnnotationTypes": ["classification"]},
                headers=_h("vc"),
            )

        r1 = client.post(
            f"/api/v1/datasets/{did}/video-classify-segments",
            headers=_h("vc"),
            json={
                "video_asset_id": vid,
                "class_id": cid,
                "start_ms": 0,
                "end_ms": 1000,
                "frame_stride": 2,
            },
        )
        assert r1.status_code == 201, r1.text
        seg_id = r1.json()["id"]
        assert r1.json()["status"] == "draft"
        assert r1.json()["frame_stride"] == 2
        assert r1.json()["class_ids"] == [cid]

        cls2 = client.post(
            f"/api/v1/projects/{pid}/classes",
            json={"name": "手套"},
            headers=_h("vc"),
        ).json()
        cid2 = cls2["id"]
        patched = client.patch(
            f"/api/v1/video-classify-segments/{seg_id}",
            headers=_h("vc"),
            json={"class_ids": [cid, cid2]},
        )
        assert patched.status_code == 200, patched.text
        assert patched.json()["class_ids"] == [cid, cid2]
        assert patched.json()["class_id"] == cid

        r_overlap = client.post(
            f"/api/v1/datasets/{did}/video-classify-segments",
            headers=_h("vc"),
            json={
                "video_asset_id": vid,
                "class_id": cid,
                "start_ms": 500,
                "end_ms": 1500,
                "frame_stride": 1,
            },
        )
        assert r_overlap.status_code == 409, r_overlap.text

        ds2 = client.post(
            f"/api/v1/projects/{pid}/datasets",
            json={"name": "仅检测", "enabledAnnotationTypes": ["rect"]},
            headers=_h("vc"),
        ).json()
        r_no = client.post(
            f"/api/v1/datasets/{ds2['id']}/video-classify-segments",
            headers=_h("vc"),
            json={
                "video_asset_id": vid,
                "class_id": cid,
                "start_ms": 0,
                "end_ms": 500,
            },
        )
        assert r_no.status_code == 422, r_no.text

        sample = client.post(
            f"/api/v1/video-classify-segments/{seg_id}/sample",
            headers=_h("vc"),
        )
        assert sample.status_code == 200, sample.text
        assert sample.json()["status"] == "sampling"

        deadline = time.time() + 45
        status = "sampling"
        body = sample.json()
        while time.time() < deadline:
            listed = client.get(
                f"/api/v1/datasets/{did}/video-classify-segments"
                f"?video_asset_id={vid}",
                headers=_h("vc"),
            ).json()
            body = next(s for s in listed if s["id"] == seg_id)
            status = body["status"]
            if status in ("ready", "failed"):
                break
            time.sleep(0.4)
        assert status == "ready", body
        assert int(body.get("stats", {}).get("sampled_count") or 0) >= 1

        members = client.get(
            f"/api/v1/datasets/{did}/assets?limit=20&offset=0",
            headers=_h("vc"),
        ).json()
        assert members["total"] >= 1
        asset_id = members["items"][0]["asset_id"]
        ann = client.get(
            f"/api/v1/datasets/{did}/assets/{asset_id}/annotation",
            headers=_h("vc"),
        ).json()
        items = ann.get("shapes", {}).get("items") or []
        got = {
            i.get("classId")
            for i in items
            if i.get("type") == "classification"
        }
        assert got == {cid, cid2}
        assert ann.get("status") == "ready"
        assert all(i.get("origin") == "manual" for i in items)
