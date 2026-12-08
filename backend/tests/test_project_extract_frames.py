"""项目级抽帧结果列表：筛选 library_id / extract_job_id 与分页形态。"""

from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from app.db.session import SessionLocal
from app.main import app
from app.models.asset import Asset
from app.models.frame_extract_job import FrameExtractJob
from app.models.library_asset import LibraryAsset


def _h(user: str) -> dict[str, str]:
    return {"X-User-Id": user}


def _add_video_with_frames(
    *,
    project_id: str,
    library_id: str,
    video_name: str,
    job_name: str,
    frame_count: int,
    user: str,
) -> tuple[UUID, UUID, list[UUID]]:
    """插入视频 + 抽帧任务 + frame 行（不跑 ffmpeg）。"""
    db = SessionLocal()
    try:
        vid = uuid4()
        job_id = uuid4()
        video = Asset(
            id=vid,
            project_id=UUID(project_id),
            media_kind="video",
            library_id=UUID(library_id),
            library_visible=True,
            origin="upload",
            content_hash=f"hash-video-{vid.hex}",
            storage_backend="local",
            storage_key=f"test/{vid}.mp4",
            filename=video_name,
            mime="video/mp4",
            fps=10.0,
            created_by=user,
        )
        db.add(video)
        db.flush()
        db.add(
            LibraryAsset(library_id=UUID(library_id), asset_id=vid),
        )
        job = FrameExtractJob(
            id=job_id,
            project_id=UUID(project_id),
            video_asset_id=vid,
            name=job_name,
            mode="stride_frames",
            stride=5,
            options={},
            status="succeeded",
            stats={"extracted_count": frame_count},
            created_by=user,
        )
        db.add(job)
        frame_ids: list[UUID] = []
        for i in range(frame_count):
            fid = uuid4()
            frame_ids.append(fid)
            db.add(
                Asset(
                    id=fid,
                    project_id=UUID(project_id),
                    media_kind="frame",
                    parent_video_id=vid,
                    frame_index=i * 5,
                    extract_job_id=job_id,
                    library_visible=False,
                    origin="extract",
                    content_hash=f"hash-frame-{fid.hex}",
                    storage_backend="local",
                    storage_key=f"test/{fid}.jpg",
                    filename=f"{video_name}_f{i}.jpg",
                    mime="image/jpeg",
                    created_by=user,
                )
            )
        db.commit()
        return vid, job_id, frame_ids
    finally:
        db.close()


def test_project_extract_frames_filter_and_pagination() -> None:
    with TestClient(app) as client:
        pid = client.post(
            "/api/v1/projects",
            json={"name": "抽帧列表"},
            headers=_h("ef1"),
        ).json()["id"]
        lib_a = client.post(
            f"/api/v1/projects/{pid}/libraries",
            json={"name": "库A"},
            headers=_h("ef1"),
        ).json()["id"]
        lib_b = client.post(
            f"/api/v1/projects/{pid}/libraries",
            json={"name": "库B"},
            headers=_h("ef1"),
        ).json()["id"]

        vid_a, job_a, frames_a = _add_video_with_frames(
            project_id=pid,
            library_id=lib_a,
            video_name="a.mp4",
            job_name="任务A",
            frame_count=3,
            user="ef1",
        )
        vid_b, job_b, frames_b = _add_video_with_frames(
            project_id=pid,
            library_id=lib_b,
            video_name="b.mp4",
            job_name="任务B",
            frame_count=2,
            user="ef1",
        )

        all_page = client.get(
            f"/api/v1/projects/{pid}/extract-frames?limit=60&offset=0",
            headers=_h("ef1"),
        )
        assert all_page.status_code == 200, all_page.text
        body = all_page.json()
        assert set(body.keys()) >= {"items", "total", "limit", "offset"}
        assert body["limit"] == 60
        assert body["offset"] == 0
        assert body["total"] == 5
        assert len(body["items"]) == 5
        sample = body["items"][0]
        for key in (
            "asset_id",
            "filename",
            "created_at",
            "library_id",
            "library_name",
            "extract_job_id",
            "extract_job_name",
            "video_asset_id",
            "video_filename",
            "frame_index",
            "time_ms",
        ):
            assert key in sample

        by_lib = client.get(
            f"/api/v1/projects/{pid}/extract-frames"
            f"?library_id={lib_a}&limit=60&offset=0",
            headers=_h("ef1"),
        )
        assert by_lib.status_code == 200, by_lib.text
        lib_body = by_lib.json()
        assert lib_body["total"] == 3
        assert {i["asset_id"] for i in lib_body["items"]} == {
            str(x) for x in frames_a
        }
        assert all(i["library_id"] == lib_a for i in lib_body["items"])
        assert all(i["library_name"] == "库A" for i in lib_body["items"])
        assert all(i["extract_job_id"] == str(job_a) for i in lib_body["items"])

        by_job = client.get(
            f"/api/v1/projects/{pid}/extract-frames"
            f"?extract_job_id={job_b}&limit=60&offset=0",
            headers=_h("ef1"),
        )
        assert by_job.status_code == 200, by_job.text
        job_body = by_job.json()
        assert job_body["total"] == 2
        assert {i["asset_id"] for i in job_body["items"]} == {
            str(x) for x in frames_b
        }
        assert all(i["extract_job_name"] == "任务B" for i in job_body["items"])

        by_video = client.get(
            f"/api/v1/projects/{pid}/extract-frames"
            f"?video_asset_id={vid_a}&limit=60&offset=0",
            headers=_h("ef1"),
        )
        assert by_video.status_code == 200, by_video.text
        video_body = by_video.json()
        assert video_body["total"] == 3
        assert {i["asset_id"] for i in video_body["items"]} == {
            str(x) for x in frames_a
        }
        assert all(i["video_asset_id"] == str(vid_a) for i in video_body["items"])
        assert all(i["video_filename"] == "a.mp4" for i in video_body["items"])
        _ = vid_b  # 成对创建，筛选用 vid_a

        page0 = client.get(
            f"/api/v1/projects/{pid}/extract-frames?limit=2&offset=0",
            headers=_h("ef1"),
        ).json()
        page1 = client.get(
            f"/api/v1/projects/{pid}/extract-frames?limit=2&offset=2",
            headers=_h("ef1"),
        ).json()
        assert page0["total"] == 5
        assert len(page0["items"]) == 2
        assert page1["total"] == 5
        assert len(page1["items"]) == 2
        assert {i["asset_id"] for i in page0["items"]}.isdisjoint(
            {i["asset_id"] for i in page1["items"]}
        )

        both = client.get(
            f"/api/v1/projects/{pid}/extract-frames"
            f"?library_id={lib_a}&extract_job_id={job_b}&limit=60&offset=0",
            headers=_h("ef1"),
        ).json()
        assert both["total"] == 0
        assert both["items"] == []
