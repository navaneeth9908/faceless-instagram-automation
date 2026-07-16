"""Tests for durable Telegram video approval jobs."""

from modules.video_jobs import (
    create_video_job,
    get_bot_offset,
    get_video_job,
    init_video_jobs,
    set_bot_offset,
    update_video_job,
)


def test_video_job_lifecycle_and_bot_offset(tmp_path):
    db_path = tmp_path / "jobs.db"
    init_video_jobs(db_path)

    create_video_job(
        db_path,
        job_id="job123",
        source_url="https://youtu.be/example",
        status="processing",
    )
    update_video_job(
        db_path,
        "job123",
        status="pending_approval",
        title="WHY THIS MATTERS",
        caption="A useful explanation.",
        hashtags="#AI #Technology #Science",
        telegram_file_id="file-abc",
        telegram_message_id=42,
        selection_json='{"segments": []}',
    )

    job = get_video_job(db_path, "job123")
    assert job is not None
    assert job["status"] == "pending_approval"
    assert job["telegram_file_id"] == "file-abc"
    assert job["telegram_message_id"] == 42

    assert get_bot_offset(db_path) == 0
    set_bot_offset(db_path, 88)
    assert get_bot_offset(db_path) == 88
