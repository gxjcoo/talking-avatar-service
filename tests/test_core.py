"""Core unit tests for Talking Avatar Service (SQLite job lifecycle & backend factory)."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import app.config as app_config
import app.db as app_db
from app.avatar.backend import (
    DemoAvatarBackend,
    MuseTalkBackend,
    MuseTalkHighQualityBackend,
    get_avatar_backend,
)
from app.jobs import repository


class TestJobRepository(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_jobs.db"
        self.p1 = patch.object(app_db, "DB_PATH", self.db_path)
        self.p2 = patch.object(app_db, "ensure_directories", lambda: self.db_path.parent.mkdir(parents=True, exist_ok=True))
        self.p1.start()
        self.p2.start()
        app_db.init_db()

    def tearDown(self):
        self.p1.stop()
        self.p2.stop()
        self.tmpdir.cleanup()

    def test_create_list_and_dequeue_job(self):
        job = repository.create_job(
            job_id="job_001",
            title="Demo Clip",
            image_path=Path("avatar.png"),
            audio_path=Path("voice.wav"),
            mode="demo",
            aspect_ratio="9:16",
            width=720,
            height=1280,
            fps=25,
            motion_template="presenter",
            audio_seconds=12.5,
        )
        self.assertEqual(job["id"], "job_001")
        self.assertEqual(job["status"], "queued")
        self.assertEqual(job["progress"], 0)

        jobs = repository.list_jobs()
        self.assertEqual(len(jobs), 1)

        next_job = repository.get_next_queued_job()
        self.assertIsNotNone(next_job)
        self.assertEqual(next_job["id"], "job_001")

        repository.update_job("job_001", status="completed", progress=100, message="Done")
        updated = repository.get_job("job_001")
        self.assertEqual(updated["status"], "completed")
        self.assertEqual(updated["progress"], 100)
        self.assertIsNone(repository.get_next_queued_job())


class TestAvatarBackendFactory(unittest.TestCase):
    def test_backend_selection(self):
        self.assertIsInstance(get_avatar_backend("demo"), DemoAvatarBackend)
        self.assertIsInstance(get_avatar_backend("musetalk"), MuseTalkBackend)
        self.assertIsInstance(get_avatar_backend("musetalk_hq"), MuseTalkHighQualityBackend)


if __name__ == "__main__":
    unittest.main()
