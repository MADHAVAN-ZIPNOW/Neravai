import os
import shutil
from typing import Optional

from app.core.fsutil import data_dir
from app.db.connection import db
from app.db.jobs_repo import add_event, get_job, update_job


class JobContext:
    """Everything a stage needs. Rebuilt from the database so any stage can resume after a crash."""

    def __init__(self, job_id: int):
        self.job_id = job_id
        self.reload()

    def reload(self) -> None:
        with db() as conn:
            self.job = get_job(conn, self.job_id)
        self.meta = dict(self.job["meta"] or {})

    @property
    def source_path(self) -> str:
        return self.job["source_path"]

    @property
    def version_id(self) -> Optional[int]:
        return self.job["document_version_id"]

    @property
    def document_id(self) -> Optional[int]:
        return self.meta.get("document_id")

    @property
    def work_dir(self) -> str:
        key = (self.meta.get("file_hash") or "")[:16] or f"j{self.job_id}"
        return os.path.join(data_dir("processing"), ".work", key)

    @property
    def normalized_pdf(self) -> Optional[str]:
        return self.meta.get("normalized_pdf")

    def save_meta(self) -> None:
        with db() as conn:
            update_job(conn, self.job_id, meta=self.meta)

    def set_job(self, **fields) -> None:
        with db() as conn:
            update_job(conn, self.job_id, **fields)
        self.reload()

    def event(self, stage: str, status: str, message: Optional[str] = None,
              duration_ms: Optional[int] = None) -> None:
        with db() as conn:
            add_event(conn, self.job_id, stage, status, message, duration_ms)

    def info(self, stage: str, message: str) -> None:
        self.event(stage, "INFO", message)

    def warn(self, stage: str, message: str) -> None:
        warnings = self.meta.setdefault("warnings", [])
        if message not in warnings:
            warnings.append(message)
        self.save_meta()  # stages reload the job from the database, so unsaved warnings would be lost
        self.event(stage, "WARNING", message)

    def clean_work_dir(self) -> None:
        shutil.rmtree(self.work_dir, ignore_errors=True)
