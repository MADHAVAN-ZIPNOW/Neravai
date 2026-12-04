import asyncio
import json
from typing import List

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

from app.api.auth import current_user
from app.db.connection import db

router = APIRouter(prefix="/api", dependencies=[Depends(current_user)])
POLL_SECONDS = 1.0
KEEPALIVE_SECONDS = 15


def newest_event_id() -> int:
    with db() as conn:
        return conn.execute("SELECT coalesce(max(id), 0) AS id FROM job_events").fetchone()["id"]


def events_after(last_id: int) -> List[dict]:
    with db() as conn:
        return conn.execute(
            "SELECT e.id, e.job_id, coalesce(j.file_name, '') AS file_name, e.stage, e.status, e.message, "
            "e.created_at FROM job_events e JOIN ingestion_jobs j ON j.id = e.job_id "
            "WHERE e.id > %s ORDER BY e.id LIMIT 200", (last_id,)).fetchall()


@router.get("/events", summary="Stream job events live",
    description=(
        "Opens a server-sent event stream of ingestion job events as they happen, with keepalive comments while idle. Any signed-in user."
    ),
    responses={401: {"description": "Missing or invalid credentials."}})
async def stream_events(request: Request):
    async def generate():
        last_id = await run_in_threadpool(newest_event_id)
        idle = 0.0
        yield ": connected\n\n"
        while not await request.is_disconnected():
            rows = await run_in_threadpool(events_after, last_id)
            for row in rows:
                last_id = row["id"]
                payload = {"type": "job_event", "job_id": row["job_id"], "file_name": row["file_name"],
                           "stage": row["stage"], "status": row["status"], "message": row["message"],
                           "created_at": row["created_at"].isoformat()}
                yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
                idle = 0.0
            await asyncio.sleep(POLL_SECONDS)
            idle += POLL_SECONDS
            if idle >= KEEPALIVE_SECONDS:
                yield ": keepalive\n\n"
                idle = 0.0

    return StreamingResponse(generate(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
